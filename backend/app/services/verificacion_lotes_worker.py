"""Un recorrido de verificación por pedido. Nunca solicita CAE."""

from datetime import datetime, timezone
from time import time

from sqlalchemy import select, text, update

from app.models.lote_comprobante import (
    LoteComprobante as Lote,
    LoteComprobanteEvento as Evento,
)
from app.services.lote_comprobantes_service import LoteComprobanteConflictoError

PENDIENTE = "verificacion_lote_en_curso"
# La concesión solo coordina consultas de lectura. No vence reservas fiscales.
CONCESION_SEGUNDOS = 300


def _tareas():
    return (
        select(Evento)
        .select_from(Evento)
        .join(Lote, Lote.id == Evento.lote_id)
        .where(
            Lote.estado == "requiere_reconciliacion",
            Evento.accion == PENDIENTE,
            Evento.metadata_json["operacion_id"].as_string()
            == Lote.metadata_json["operacion_idempotente_id"].as_string(),
        )
    )


async def en_curso(db, lote_id, op_id):
    return (
        await db.scalar(
            _tareas()
            .with_only_columns(Evento.id)
            .where(
                Evento.lote_id == lote_id,
                Evento.metadata_json["operacion_id"].as_integer() == op_id,
            )
            .limit(1)
        )
    ) is not None


async def solicitar(servicio, lote_id, empresa_id, usuario_id, op_id):
    """Serializa pedidos por operación y conserva quién pidió las consultas."""
    db = servicio.db
    await db.rollback()
    if db.get_bind().dialect.name == "sqlite":
        await db.execute(text("BEGIN IMMEDIATE"))
    grafo = await servicio._grafo(lote_id, empresa_id, op_id, bloquear=True)
    await servicio._acceso(usuario_id, empresa_id, publicar=True)
    if grafo is None:
        raise LoteComprobanteConflictoError("Actualizá el lote antes de verificar.")
    if not await en_curso(db, lote_id, op_id):
        db.add(
            Evento(
                accion=PENDIENTE,
                lote_id=lote_id,
                usuario_id=usuario_id,
                metadata_json={
                    "operacion_id": op_id,
                    "empresa_id": empresa_id,
                    "despues": 0,
                    "turno": 0,
                    "disponible": 0,
                },
            )
        )
    respuesta = grafo.resumen()
    respuesta.en_curso = True
    await db.commit()
    return respuesta


async def proxima(db):
    return await db.scalar(
        _tareas()
        .with_only_columns(Evento.id)
        .where(Evento.metadata_json["disponible"].as_integer() <= int(time()))
        .order_by(Evento.metadata_json["disponible"].as_integer(), Evento.id)
        .limit(1)
    )


def _actualizar(id_evento, turno):
    return (
        update(Evento)
        .where(
            Evento.id == id_evento,
            Evento.accion == PENDIENTE,
            Evento.metadata_json["turno"].as_integer() == turno,
        )
        .execution_options(synchronize_session=False)
    )


async def procesar_pagina(db, id_evento):
    """Solo el dueño del turno avanza el cursor tras guardar los CAE."""
    from app.services.reconciliacion_lote_service import ReconciliacionLoteService

    evento = await db.scalar(_tareas().where(Evento.id == id_evento))
    if evento is None or evento.metadata_json["disponible"] > int(time()):
        return
    datos = dict(evento.metadata_json)
    lote_id, usuario_id = evento.lote_id, evento.usuario_id
    turno = datos["turno"]
    datos.update(turno=turno + 1, disponible=int(time()) + CONCESION_SEGUNDOS)
    toma = await db.execute(_actualizar(id_evento, turno).values(metadata_json=datos))
    await db.commit()
    if toma.rowcount != 1:
        return
    try:
        if not usuario_id:
            raise PermissionError
        estado = await ReconciliacionLoteService(db).verificar(
            lote_id,
            datos["empresa_id"],
            usuario_id,
            datos["operacion_id"],
            datos["despues"],
        )
        siguiente = estado.siguiente
    except (PermissionError, LoteComprobanteConflictoError):
        await _guardar(db, id_evento, datos, "verificacion_lote_interrumpida")
        return
    except Exception:
        await _guardar(db, id_evento, datos, "verificacion_lote_interrumpida")
        raise
    if siguiente is not None:
        datos.update(despues=siguiente, disponible=int(time()))
    await _guardar(
        db,
        id_evento,
        datos,
        PENDIENTE if siguiente is not None else "verificacion_lote_finalizada",
    )


async def _guardar(db, id_evento, datos, accion):
    await db.rollback()
    if accion != PENDIENTE:
        datos["fin"] = datetime.now(timezone.utc).isoformat()
    await db.execute(
        _actualizar(id_evento, datos["turno"]).values(
            accion=accion, metadata_json=datos
        )
    )
    await db.commit()
