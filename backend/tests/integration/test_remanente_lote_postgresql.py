"""La selección confirmada tiene un único dueño incluso entre dos sesiones."""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.lote_comprobante import LoteComprobanteEvento as Evento
from app.models.lote_comprobante import LoteComprobanteGrupo as Grupo
from tests.integration.test_integridad_fiscal_postgresql import (
    _reset_schema,
    _run_alembic,
)
from tests.postgresql_harness import require_disposable_postgres_url
from tests.test_remanente_lote import cerrar, encolar


@pytest.mark.integration
async def test_dos_confirmaciones_distintas_encolan_una_sola_vez(monkeypatch):
    url = require_disposable_postgres_url(purpose="confirmación del remanente")
    await _reset_schema(url)
    _run_alembic("upgrade", "head", url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as db:
            wsfe, params, ids, servicio = await cerrar(db, monkeypatch)
            plan = await servicio.preparar_remanente(*params)

        async def confirmar(clave):
            async with factory() as db:
                try:
                    respuesta = await encolar(
                        db, params, [ids[3]], plan.confirmacion_fecha_fiscal, clave
                    )
                except HTTPException as exc:
                    assert exc.status_code == 409, exc.detail
                    return "conflicto"
                return respuesta.lote.estado

        resultados = await asyncio.wait_for(
            asyncio.gather(confirmar("remanente-uno"), confirmar("remanente-dos")),
            timeout=30,
        )
        assert sorted(resultados) == ["conflicto", "en_cola"]
        async with factory() as db:
            evento = (
                await db.scalars(
                    select(Evento).where(Evento.accion == "remanente_encolado")
                )
            ).one()
            assert evento.metadata_json["grupo_ids"] == [ids[3]]
            assert list(await db.scalars(select(Grupo.estado).order_by(Grupo.id))) == [
                "autorizado",
                "autorizado",
                "autorizado",
                "validado",
            ]
        assert wsfe.consultas == [2, 3]
    finally:
        await engine.dispose()
