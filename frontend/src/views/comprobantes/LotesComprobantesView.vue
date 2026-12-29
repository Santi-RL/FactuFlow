<script setup lang="ts">
import FechaArgentina from "@/components/ui/FechaArgentina.vue";
import { formatearFecha, formatearMoneda, formatearNumero } from "@/composables/useFormatters";
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";

import ConfirmDialog from "@/components/common/ConfirmDialog.vue";
import ReanudarTramoLote from "@/components/comprobantes/ReanudarTramoLote.vue";
import RemanenteLote from "@/components/comprobantes/RemanenteLote.vue";
import DuplicadosLoteDialog from "@/components/comprobantes/DuplicadosLoteDialog.vue";
import Pagination from "@/components/common/Pagination.vue";
import BaseAlert from "@/components/ui/BaseAlert.vue";
import BaseButton from "@/components/ui/BaseButton.vue";
import BaseCard from "@/components/ui/BaseCard.vue";
import BaseEmpty from "@/components/ui/BaseEmpty.vue";
import BaseInput from "@/components/ui/BaseInput.vue";
import BaseSelect from "@/components/ui/BaseSelect.vue";
import BaseSpinner from "@/components/ui/BaseSpinner.vue";
import { useNotification } from "@/composables/useNotification";
import formatosImportacionService from "@/services/formatos-importacion.service";
import lotesComprobantesService from "@/services/lotes-comprobantes.service";
import perfilesCargaMasivaService from "@/services/perfiles-carga-masiva.service";
import { useEmpresaStore } from "@/stores/empresa";
import { usePuntosVentaStore } from "@/stores/puntos_venta";
import type {
  FormatoImportacion,
  FormatoImportacionCandidato,
  FormatoImportacionDeteccion,
} from "@/types/formato-importacion";
import type { PerfilCargaMasiva } from "@/types/perfil-carga-masiva";
import type { PuntoVenta } from "@/types/punto_venta";
import {
  ESTADOS_GRUPO_COLOR,
  ESTADOS_GRUPO_NOMBRES,
  ESTADOS_LOTE_COLOR,
  ESTADOS_LOTE_NOMBRES,
  type ControlDuplicadosLote,
  type DuplicadosCoincidenciasPage,
  type DuplicadosErrorDetail,
  type DuplicadosImportes,
  type LoteComprobante,
  type LoteComprobanteGrupoDetalle,
  type LoteComprobanteSeguimiento,
  type LoteComprobanteResumen,
  type LoteOpcionesFechas,
  type ReconciliacionExternaItem,
  type VerificacionLote,
  type PlanRemanente,
} from "@/types/lote-comprobante";
import {
  resolverPerfilCargaMasiva,
  seleccionarPerfilInicial,
} from "@/utils/perfiles-carga-masiva";
import { calcularProgresoLote } from "@/utils/lote-progress";
import { formatearFechaHoraArgentina } from "@/utils/instantes";
import {
  ArchiveBoxIcon,
  ArrowDownTrayIcon,
  ArrowPathIcon,
  CheckCircleIcon,
  CloudArrowUpIcon,
  Cog6ToothIcon,
  DocumentDuplicateIcon,
  ExclamationTriangleIcon,
  InformationCircleIcon,
  TrashIcon,
} from "@heroicons/vue/24/outline";

const empresaStore = useEmpresaStore();
const puntosVentaStore = usePuntosVentaStore();
const { showError, showInfo, showSuccess, showWarning } = useNotification();
const GRUPOS_LOTE_PER_PAGE = 100;
const POLLING_SEGUIMIENTO_INICIAL_MS = 3000;
const POLLING_SEGUIMIENTO_INTERMEDIO_MS = 5000;
const POLLING_SEGUIMIENTO_LARGO_MS = 10000;
const POLLING_SEGUIMIENTO_UMBRAL_INTERMEDIO_MS = 30000;
const POLLING_SEGUIMIENTO_UMBRAL_LARGO_MS = 120000;
const POLLING_SEGUIMIENTO_BACKOFF_MAX_MS = 15000;

interface ArcaBatchMetadata {
  fallback_unitario?: boolean;
  fallback_motivo?: unknown;
  reg_x_req?: unknown;
  chunk_size?: unknown;
  modo?: unknown;
}

const fileInputRef = ref<HTMLInputElement | null>(null);
const archivoSeleccionado = ref<File | null>(null);
const formatosImportacion = ref<FormatoImportacion[]>([]);
const perfilesCargaMasiva = ref<PerfilCargaMasiva[]>([]);
const puntosVenta = ref<PuntoVenta[]>([]);
const deteccionFormato = ref<FormatoImportacionDeteccion | null>(null);
const formatoSeleccionadoId = ref<string | number>("");
const perfilSeleccionadoId = ref<string | number>("");
const perfilAplicadoId = ref<number | null>(null);
const formatoAplicadoPorPerfilId = ref<number | null>(null);
const configuracionModificada = ref(false);
const aplicandoPerfil = ref(false);
const puntoVentaModo = ref<"archivo" | "fijo">("archivo");
const puntoVentaNumero = ref<number | "">("");
const conceptoModo = ref<"productos" | "servicios" | "archivo" | "">("");
const descripcionItemModo = ref<"archivo" | "fija" | "">("");
const descripcionItemFija = ref("");
const fechaEmisionModo = ref<"archivo" | "fija" | "">("");
const fechaEmisionFija = ref("");
const fechaServicioDesdeModo = ref<"archivo" | "fija" | "">("");
const fechaServicioDesdeFija = ref("");
const fechaServicioHastaModo = ref<"archivo" | "fija" | "">("");
const fechaServicioHastaFija = ref("");
const fechaVtoPagoModo = ref<"archivo" | "fija" | "">("");
const fechaVtoPagoFija = ref("");
const lotes = ref<LoteComprobante[]>([]);
const loteActual = ref<LoteComprobanteResumen | null>(null);
const gruposLote = ref<LoteComprobanteGrupoDetalle[]>([]);
const gruposLotePage = ref(1);
const gruposLotePerPage = ref(GRUPOS_LOTE_PER_PAGE);
const gruposLoteTotal = ref(0);
const gruposLoteTotalPages = ref(0);
const grupoEstadoFiltro = ref<string | number>("");
const detalleComprobantesAbierto = ref(false);
const resolucionPendientesAbierta = ref(false);
const verificando = ref(false);
const siguienteVerificacion = ref<number | null>(null);

const loadingLotes = ref(false);
const loadingGruposLote = ref(false);
const loadingPerfiles = ref(false);
const validandoArchivo = ref(false);
const detectandoFormato = ref(false);
const procesandoLote = ref(false);
const descargandoPlantilla = ref(false);
const descargandoObservado = ref(false);
const resolviendoLote = ref<
  "reintentar" | "descartar" | "reconciliar" | "compactar" | "eliminar" | null
>(null);
const mostrarConfirmacionFechaFiscal = ref(false);
const mostrarConfirmacionReintentoFallidos = ref(false);
const mostrarConfirmacionDuplicadoLogico = ref(false);
const mostrarConfirmacionCompactar = ref(false);
const idempotencyKeyProcesar = ref<string | null>(null);
const idempotencyKeyReintentar = ref<string | null>(null);
const confirmacionDuplicadoProcesar = ref<string | null>(null);
const confirmacionDuplicadoReintentar = ref<string | null>(null);
type AccionDuplicados = "procesar" | "reintentar" | "remanente";
const confirmacionDuplicadoPendiente = ref<AccionDuplicados | null>(null);
const revisandoRemanente = ref(false);
const revisionRemanente = ref<InstanceType<typeof RemanenteLote> | null>(null);
interface IntentoRemanente {
  plan: PlanRemanente;
  empresaId: number;
  clave: string;
}
let intentoRemanente: IntentoRemanente | null = null;
const controlDuplicadosDialogo = ref<ControlDuplicadosLote | null>(null);
const aceptacionDuplicadoPendiente = ref<string | null>(null);
const detalleCoincidencias = ref<DuplicadosCoincidenciasPage | null>(null);
const loadingDetalleCoincidencias = ref(false);
let origenFocoDialogoDuplicados: {
  elemento: HTMLButtonElement;
  empresaId: number;
  loteId: number;
} | null = null;
const confirmacionFiscalProcesarVigente = ref(false);
const confirmacionFiscalReintentarVigente = ref(false);
const motivoDescartar = ref("");
const motivoEliminar = ref("");
const externoGrupoId = ref<number | "">("");
const externoNumero = ref<number | "">("");
const externoCae = ref("");
const externoMotivo = ref("");
const pollingHandle = ref<number | null>(null);
const pollingSeguimientoEnCurso = ref(false);
const timerHandle = ref<number | null>(null);
const timerNow = ref(new Date());
const inicioProcesamientoLocal = ref<Date | null>(null);
let deteccionFormatoRequestId = 0;
let formatosImportacionRequestId = 0;
let perfilesCargaMasivaRequestId = 0;
let puntosVentaRequestId = 0;
let detalleLoteRequestId = 0;
let validacionRequestId = 0;
let gruposLoteRequestId = 0;
let detalleCoincidenciasRequestId = 0;
let operacionDuplicadosRequestId = 0;
let pollingGeneration = 0;
let pollingInicioMs: number | null = null;
let pollingLoteId: number | null = null;
let pollingErroresTemporales = 0;
let componenteDesmontado = false;
const guiaCargaMasivaExpandida = ref(false);

const empresaActiva = computed(() => empresaStore.empresaActiva);
const empresaActivaId = computed(() => empresaActiva.value?.id || null);
const loteEstadoNombre = computed(() => {
  if (!loteActual.value) return "";
  return (
    ESTADOS_LOTE_NOMBRES[loteActual.value.estado] || loteActual.value.estado
  );
});
const loteEstadoColor = computed(() => {
  if (!loteActual.value) return "bg-gray-100 text-gray-800";
  return (
    ESTADOS_LOTE_COLOR[loteActual.value.estado] || "bg-gray-100 text-gray-800"
  );
});
const arcaBatchMetadata = computed<ArcaBatchMetadata | null>(() => {
  const metadata = loteActual.value?.metadata_json;
  const arcaBatch = metadata?.arca_batch;
  if (!arcaBatch || typeof arcaBatch !== "object") return null;
  return arcaBatch as ArcaBatchMetadata;
});
const mostrarAvisoFallbackArca = computed(
  () => arcaBatchMetadata.value?.fallback_unitario === true,
);
const motivoFallbackArca = computed(() => {
  const motivo = arcaBatchMetadata.value?.fallback_motivo;
  return typeof motivo === "string" && motivo.trim() ? motivo.trim() : "";
});
const esEstadoLoteActivo = (estado?: string | null): boolean =>
  estado === "en_cola" || estado === "procesando";

const seleccionarLoteParaSeguimiento = (): LoteComprobante | null => {
  if (loteActual.value && esEstadoLoteActivo(loteActual.value.estado)) {
    return loteActual.value;
  }
  return lotes.value.find((lote) => esEstadoLoteActivo(lote.estado)) || null;
};

const hayProcesamientoEnCurso = computed(
  () => seleccionarLoteParaSeguimiento() !== null,
);
const formatosOptions = computed(() => {
  return formatosImportacion.value
    .filter((formato) => !!formato.version_vigente)
    .map((formato) => ({
      value: formato.version_vigente?.id || "",
      label: `${formato.nombre} (${formato.alcance === "global" ? "global" : "emisor"})`,
    }));
});
const plantillaSeleccionada = computed(() => {
  const selected = Number(formatoSeleccionadoId.value || 0);
  if (!selected) return null;
  return (
    formatosImportacion.value.find(
      (formato) => formato.version_vigente?.id === selected,
    ) || null
  );
});
const perfilesOptions = computed(() => [
  {
    value: "",
    label: "Sin perfil de carga masiva",
  },
  ...perfilesCargaMasiva.value.map((perfil) => ({
    value: perfil.id,
    label: perfil.es_predeterminado
      ? `${perfil.nombre} (predeterminado)`
      : perfil.nombre,
  })),
]);
const puntosVentaFactuflow = computed(() =>
  puntosVenta.value.filter((punto) => punto.seleccionable_para_emision),
);
const puntoVentaOptions = computed(() => [
  {
    value: "",
    label: puntosVentaStore.preparingForSelection
      ? "Comprobando con ARCA…"
      : "Seleccioná un punto de venta",
  },
  ...puntosVentaFactuflow.value.map((punto) => ({
    value: punto.numero,
    label: `${String(punto.numero).padStart(4, "0")}${
      punto.nombre ? ` - ${punto.nombre}` : ""
    }`,
  })),
]);
const estadosGruposOptions = computed(() => [
  { value: "", label: "Todos los estados" },
  { value: "validado", label: "Listos para emitir" },
  { value: "con_error", label: "Con observaciones" },
  { value: "autorizado", label: "Autorizados" },
  { value: "autorizado_externo", label: "Autorizados externos" },
  {
    value: "fallido",
    label: origenRemanente.value && !loteActual.value?.verificacion
      ? "Fallidos y sin enviar"
      : "Fallidos",
  },
  { value: "requiere_reconciliacion", label: "Requiere reconciliación" },
  { value: "reintentando", label: "Reintento pendiente de verificar" },
  { value: "descartado", label: "Descartados" },
]);
const perfilAplicado = computed(() => {
  if (!perfilAplicadoId.value) return null;
  return (
    perfilesCargaMasiva.value.find(
      (perfil) => perfil.id === perfilAplicadoId.value,
    ) || null
  );
});
const candidatoPrincipal = computed<FormatoImportacionCandidato | null>(() => {
  return deteccionFormato.value?.candidatos[0] || null;
});
const candidatoSeleccionado = computed<FormatoImportacionCandidato | null>(
  () => {
    const selected = Number(formatoSeleccionadoId.value || 0);
    if (!selected) {
      return (
        deteccionFormato.value?.candidatos.find(
          (candidato) => candidato.formato_version_id === null,
        ) || null
      );
    }

    return (
      deteccionFormato.value?.candidatos.find(
        (candidato) => candidato.formato_version_id === selected,
      ) || null
    );
  },
);
const requiereElegirFormato = computed(() => {
  if (!archivoSeleccionado.value || detectandoFormato.value) return false;
  if (hayConflictoFormatoPerfil.value) return true;
  if (!deteccionFormato.value) return true;
  const principal = candidatoPrincipal.value;
  if (!principal) return !formatoSeleccionadoId.value;
  if (principal.formato_version_id === null && principal.confianza === "alta") {
    return false;
  }
  return !formatoSeleccionadoId.value;
});
const hayConflictoFormatoPerfil = computed(() => {
  const perfilVersion = formatoAplicadoPorPerfilId.value;
  const principal = candidatoPrincipal.value;
  if (!perfilVersion || !principal || principal.confianza !== "alta")
    return false;
  if (principal.formato_version_id === perfilVersion) return false;
  return Number(formatoSeleccionadoId.value || 0) === perfilVersion;
});
const opcionesFechasCompletas = computed(() => {
  const requiereFechasServicio = conceptoModo.value !== "productos";
  return (
    !!fechaEmisionModo.value &&
    (fechaEmisionModo.value !== "fija" || !!fechaEmisionFija.value) &&
    (!requiereFechasServicio ||
      (!!fechaServicioDesdeModo.value &&
        (fechaServicioDesdeModo.value !== "fija" ||
          !!fechaServicioDesdeFija.value) &&
        !!fechaServicioHastaModo.value &&
        (fechaServicioHastaModo.value !== "fija" ||
          !!fechaServicioHastaFija.value) &&
        !!fechaVtoPagoModo.value &&
        (fechaVtoPagoModo.value !== "fija" || !!fechaVtoPagoFija.value)))
  );
});
const descripcionItemCompleta = computed(() => {
  return (
    !!descripcionItemModo.value &&
    (descripcionItemModo.value !== "fija" || !!descripcionItemFija.value.trim())
  );
});
const opcionesFechas = computed<LoteOpcionesFechas>(() => {
  const requiereFechasServicio = conceptoModo.value !== "productos";
  return {
    punto_venta_modo: puntoVentaModo.value,
    punto_venta_numero:
      puntoVentaModo.value === "fijo"
        ? Number(puntoVentaNumero.value)
        : undefined,
    concepto_modo: conceptoModo.value,
    descripcion_item_modo: descripcionItemModo.value,
    descripcion_item_fija: descripcionItemFija.value.trim() || undefined,
    fecha_emision_modo: fechaEmisionModo.value,
    fecha_emision_fija: fechaEmisionFija.value || undefined,
    fecha_servicio_desde_modo: requiereFechasServicio
      ? fechaServicioDesdeModo.value
      : "",
    fecha_servicio_desde_fija: requiereFechasServicio
      ? fechaServicioDesdeFija.value || undefined
      : undefined,
    fecha_servicio_hasta_modo: requiereFechasServicio
      ? fechaServicioHastaModo.value
      : "",
    fecha_servicio_hasta_fija: requiereFechasServicio
      ? fechaServicioHastaFija.value || undefined
      : undefined,
    fecha_vto_pago_modo: requiereFechasServicio ? fechaVtoPagoModo.value : "",
    fecha_vto_pago_fija: requiereFechasServicio
      ? fechaVtoPagoFija.value || undefined
      : undefined,
  };
});
const puedeValidar = computed(
  () =>
    !!archivoSeleccionado.value &&
    !!empresaActivaId.value &&
    !puntosVentaStore.preparingForSelection &&
    !detectandoFormato.value &&
    !requiereElegirFormato.value &&
    (puntoVentaModo.value === "archivo" || !!puntoVentaNumero.value) &&
    !!conceptoModo.value &&
    descripcionItemCompleta.value &&
    opcionesFechasCompletas.value,
);
const requisitosValidacion = computed(() => [
  {
    label: "Emisor activo",
    detalle:
      empresaActiva.value?.razon_social ||
      "Seleccioná el emisor antes de cargar.",
    completo: !!empresaActivaId.value,
  },
  {
    label: "Archivo y plantilla",
    detalle: archivoSeleccionado.value
      ? detectandoFormato.value
        ? "Analizando encabezados del Excel."
        : requiereElegirFormato.value
          ? "Falta confirmar la plantilla/formato."
          : "Archivo y plantilla/formato confirmados."
      : "Subí un archivo .xlsx para empezar.",
    completo:
      !!archivoSeleccionado.value &&
      !detectandoFormato.value &&
      !requiereElegirFormato.value,
  },
  {
    label: "Punto de venta",
    detalle:
      puntoVentaModo.value === "archivo"
        ? "Se usará el punto definido en el archivo."
        : puntoVentaNumero.value
          ? `Se usará el punto ${String(puntoVentaNumero.value).padStart(4, "0")}.`
          : "Falta elegir el punto fijo del emisor.",
    completo: puntoVentaModo.value === "archivo" || !!puntoVentaNumero.value,
  },
  {
    label: "Concepto fiscal ARCA",
    detalle:
      conceptoModo.value === "productos"
        ? "Productos."
        : conceptoModo.value === "servicios"
          ? "Servicios."
          : conceptoModo.value === "archivo"
            ? "Definido por columna del archivo."
            : "Falta definir productos, servicios o archivo.",
    completo: !!conceptoModo.value,
  },
  {
    label: "Descripción facturada",
    detalle:
      descripcionItemModo.value === "archivo"
        ? "Se usará la descripción del archivo."
        : descripcionItemModo.value === "fija"
          ? descripcionItemFija.value.trim() ||
            "Falta completar la descripción fija."
          : "Falta definir origen o texto fijo.",
    completo: descripcionItemCompleta.value,
  },
  {
    label: "Fechas fiscales",
    detalle: opcionesFechasCompletas.value
      ? "Fechas requeridas completas."
      : "Falta completar fecha de emisión y, si aplica, servicios.",
    completo: opcionesFechasCompletas.value,
  },
]);
const requisitosCompletosValidacion = computed(
  () =>
    requisitosValidacion.value.filter((requisito) => requisito.completo).length,
);
const totalRequisitosValidacion = computed(
  () => requisitosValidacion.value.length,
);
const requisitosPendientesValidacion = computed(
  () => totalRequisitosValidacion.value - requisitosCompletosValidacion.value,
);
const resumenRequisitosValidacion = computed(() => {
  if (puedeValidar.value) return "Requisitos completos para validar";
  return `${requisitosPendientesValidacion.value} requisito${
    requisitosPendientesValidacion.value === 1 ? "" : "s"
  } pendiente${requisitosPendientesValidacion.value === 1 ? "" : "s"}`;
});
const puedeProcesar = computed(() => {
  if (!loteActual.value) return false;

  return (
    !loteActual.value.bloqueo_emision &&
    loteActual.value.grupos_validos > 0 &&
    loteActual.value.estado === "validado"
  );
});
const requiereRevisionDuplicados = (
  control: ControlDuplicadosLote | null | undefined,
) =>
  ["requiere_confirmacion", "operacion_en_curso"].includes(
    control?.estado || "",
  );
const presentarMensajeValidacion = (mensaje: string | null | undefined) => {
  const original = mensaje?.trim() || "";
  return original.replace(/\s+y\s+puede emitirse\.?\s*$/i, ".");
};
const presentarMensajeLote = (
  mensaje: string | null | undefined,
  control: ControlDuplicadosLote | null | undefined,
) => {
  const original = mensaje?.trim() || "";
  if (!requiereRevisionDuplicados(control)) return original;

  const validacion = presentarMensajeValidacion(original);
  if (validacion === original) return original;
  return `${validacion} La revisión de coincidencias sigue pendiente.`;
};
const hayRevisionDuplicadosPendiente = computed(() =>
  requiereRevisionDuplicados(loteActual.value?.control_duplicados),
);
const mensajeResumenLotePresentacion = computed(
  () =>
    loteActual.value?.bloqueo_emision ||
    presentarMensajeLote(
      loteActual.value?.mensaje_resumen,
      loteActual.value?.control_duplicados,
    ),
);
const mensajePrincipalGrupo = (grupo: LoteComprobanteGrupoDetalle) => {
  if (
    loteActual.value?.bloqueo_emision &&
    grupo.estado === "validado" &&
    grupo.mensajes_json[0] === "Validado correctamente. Listo para emitir."
  ) {
    return "Validado. La emisión del lote sigue pendiente.";
  }
  if (grupo.mensajes_json[0]) return grupo.mensajes_json[0];
  return hayRevisionDuplicadosPendiente.value
    ? "Sin errores de validación en este comprobante. La revisión general de coincidencias del lote sigue pendiente."
    : "Sin observaciones";
};

const hayFallidosParaReintentar = computed(
  () =>
    loteActual.value?.estado !== "requiere_reconciliacion" &&
    (loteActual.value?.grupos_fallidos || 0) > 0,
);
const gruposRequierenReconciliacionVisibles = computed(() =>
  gruposLote.value.filter((grupo) =>
    ["requiere_reconciliacion", "reintentando"].includes(grupo.estado),
  ),
);
const totalPendientesResolucion = computed(() => {
  const lote = loteActual.value;
  if (!lote) return 0;
  if (lote.estado === "requiere_reconciliacion") {
    return lote.total_grupos - lote.grupos_emitidos -
      lote.grupos_reconciliados_externos - lote.grupos_descartados;
  }
  return lote.grupos_validos + lote.grupos_con_error + lote.grupos_fallidos;
});
const gruposDescartablesVisibles = computed(() =>
  gruposLote.value.filter((grupo) =>
    ["validado", "con_error", "fallido"].includes(grupo.estado),
  ),
);
const gruposReconciliablesVisibles = computed(() =>
  gruposLote.value.filter(
    (grupo) =>
      !grupo.verificacion_propia &&
      [
        "validado",
        "con_error",
        "fallido",
        "requiere_reconciliacion",
        "reintentando",
      ].includes(grupo.estado),
  ),
);
const gruposDescartablesVisiblesIds = computed(() =>
  gruposDescartablesVisibles.value.map((grupo) => grupo.id),
);
const hayPendientesResolucionVisibles = computed(
  () =>
    gruposDescartablesVisibles.value.length > 0 ||
    gruposReconciliablesVisibles.value.length > 0,
);
const actualizarDetalleComprobantesAbierto = (event: Event) => {
  detalleComprobantesAbierto.value = (
    event.currentTarget as HTMLDetailsElement
  ).open;
};
const actualizarResolucionPendientesAbierta = (event: Event) => {
  resolucionPendientesAbierta.value = (
    event.currentTarget as HTMLDetailsElement
  ).open;
};

watch(
  () => loteActual.value?.id,
  () => {
    detalleComprobantesAbierto.value = false;
    resolucionPendientesAbierta.value = false;
  },
);

const loteCerrado = computed(() =>
  ["completado", "cerrado_reconciliado", "cerrado_con_descartes"].includes(
    loteActual.value?.estado || "",
  ),
);
const puedeCompactarLote = computed(
  () =>
    !!loteActual.value && loteCerrado.value && !loteActual.value.compactado_at,
);
const puedeEliminarLote = computed(() => {
  if (!loteActual.value) return false;
  if (
    ["en_cola", "procesando", "requiere_reconciliacion"].includes(
      loteActual.value.estado,
    )
  ) {
    return false;
  }
  return (
    loteActual.value.grupos_emitidos === 0 &&
    loteActual.value.grupos_reconciliados_externos === 0
  );
});
const grupoExternoSeleccionado = computed(() =>
  gruposReconciliablesVisibles.value.find(
    (grupo) => grupo.id === Number(externoGrupoId.value || 0),
  ),
);
const grupoExternoOptions = computed(() => [
  { value: "", label: "Seleccioná un comprobante visible" },
  ...gruposReconciliablesVisibles.value.map((grupo) => ({
    value: grupo.id,
    label: `${grupo.comprobante_ref} · ${formatMoney(grupo.total_estimado)}`,
  })),
]);
const puedeReconciliarExterno = computed(() => {
  return (
    detalleComprobantesAbierto.value &&
    !!grupoExternoSeleccionado.value &&
    Number(externoNumero.value || 0) > 0 &&
    externoMotivo.value.trim().length >= 3
  );
});
const puedeDescartarVisibles = computed(
  () =>
    detalleComprobantesAbierto.value &&
    loteActual.value?.estado !== "requiere_reconciliacion" &&
    gruposDescartablesVisiblesIds.value.length > 0 &&
    motivoDescartar.value.trim().length >= 3,
);
const resumenOperativo = computed(() => {
  if (!loteActual.value) return [];

  return [
    {
      label: "Comprobantes detectados",
      value: loteActual.value.total_grupos,
      hint: "Cada comprobante_ref forma un comprobante real para ARCA.",
    },
    {
      label: "Listos para emitir",
      value: loteActual.value.grupos_validos,
      hint: "Son los comprobantes que pasaron todas las validaciones previas.",
    },
    {
      label: "Con observaciones",
      value: loteActual.value.grupos_con_error,
      hint: "Necesitan corrección antes de volver a subir el archivo.",
    },
    {
      label: "Ya emitidos",
      value: loteActual.value.grupos_emitidos,
      hint: "Comprobantes autorizados con CAE.",
    },
    {
      label: "Emitidos fuera",
      value: loteActual.value.grupos_reconciliados_externos,
      hint: "Comprobantes reconciliados desde ARCA Web.",
    },
    {
      label: "Descartados",
      value: loteActual.value.grupos_descartados,
      hint: "Pendientes cerrados por decisión operativa.",
    },
  ];
});
const totalesListosParaEmitir = computed(() => {
  const totales = loteActual.value?.totales_listos_para_emitir;
  return {
    comprobantes: totales?.comprobantes || 0,
    neto: totales?.neto || 0,
    iva21: totales?.iva21 || 0,
    iva105: totales?.iva105 || 0,
    iva27: totales?.iva27 || 0,
    total: totales?.total || 0,
    valoresInvalidos: totales?.valores_invalidos || 0,
  };
});
const progresoLote = computed(() => {
  if (!loteActual.value) return null;
  const inicioLocal = ["en_cola", "procesando"].includes(
    loteActual.value.estado,
  )
    ? inicioProcesamientoLocal.value
    : null;
  return calcularProgresoLote(loteActual.value, timerNow.value, inicioLocal);
});
const esperandoResultado = computed(() => {
  const avance = progresoLote.value;
  return (
    !!avance?.estaProcesando &&
    avance.totalEmitible > 0 &&
    avance.procesados >= avance.totalEmitible
  );
});
// El redondeo puede dar 100 % aun cuando falten comprobantes.
const porcentajeProcesado = computed(() =>
  Math.min(99, progresoLote.value?.porcentaje || 0),
);
const resumenAvanceLote = computed(() => {
  if (!progresoLote.value) return "Sin lote seleccionado";
  if (progresoLote.value.totalEmitible === 0) {
    return "No hay comprobantes listos para emitir";
  }
  if (progresoLote.value.estaEnCola) {
    return `En cola para procesar ${progresoLote.value.totalEmitible} comprobantes`;
  }
  if (progresoLote.value.estaProcesando) {
    return `Procesando ${progresoLote.value.procesados} de ${progresoLote.value.totalEmitible} comprobantes`;
  }
  return `${progresoLote.value.procesados} de ${progresoLote.value.totalEmitible} comprobantes procesados`;
});
const detalleAvanceLote = computed(() => {
  if (!progresoLote.value) return "";
  if (loteActual.value?.metadata_json?.reintento_background) {
    const progreso = progresoLote.value;
    return `Seleccionados ${progreso.totalEmitible} · Autorizados ${progreso.autorizados} · Fallidos ${progreso.fallidos} · Pendientes ${progreso.pendientes} · Inciertos ${progreso.inciertos}`;
  }
  return `Emitidos ${loteActual.value?.grupos_emitidos || 0} · Fallidos ${
    loteActual.value?.grupos_fallidos || 0
  } · Pendientes ${progresoLote.value.pendientes}`;
});
const mostrarBarraIndeterminada = computed(() => {
  return (
    !!progresoLote.value &&
    progresoLote.value.estaActivo &&
    (progresoLote.value.estaEnCola ||
      progresoLote.value.procesados === 0 ||
      esperandoResultado.value)
  );
});
const tiempoRestanteTexto = computed(() => {
  if (!progresoLote.value) return "-";
  if (progresoLote.value.estaActivo) return progresoLote.value.restanteTexto;
  if (progresoLote.value.restanteSegundos === 0) return "00:00";
  return "-";
});
const necesitaCorreccion = computed(() => {
  return !!loteActual.value && loteActual.value.grupos_con_error > 0;
});

const siguienteAccionLote = computed(() => {
  if (!loteActual.value) return "";
  if (progresoLote.value?.estaActivo) {
    return "Seguir el avance sin recargar ni reintentar el lote.";
  }
  if (loteActual.value.bloqueo_emision) {
    return "Cuando se resuelva la emisión anterior, actualizá el lote. No hace falta volver a cargar el Excel.";
  }
  if (puedeProcesar.value) {
    return "Revisar totales y emitir solo después de confirmar la advertencia fiscal.";
  }
  if (loteActual.value.estado === "requiere_reconciliacion") {
    if (loteActual.value.verificacion?.en_curso) {
      return "Verificación en curso. Podés cerrar esta pantalla y volver más tarde. No se emitirán comprobantes.";
    }
    if (loteActual.value.verificacion && siguienteVerificacion.value) {
      return "Elegí «Continuar verificación» para revisar los comprobantes restantes. No vuelvas a emitir.";
    }
    return loteActual.value.verificacion
      ? "Abrí «Resolver pendientes del lote» y elegí «Verificar estado». Si queda numeración reservada, revisá el tramo antes de confirmar."
      : "Verificá los comprobantes en ARCA antes de cualquier reintento.";
  }
  if (necesitaCorreccion.value) {
    return "Corregir observaciones desde el archivo observado y volver a validar.";
  }
  if (origenRemanente.value) {
    return "Abrí «Resolver pendientes del lote» y elegí «Revisar comprobantes sin enviar» para ver cuáles nunca se enviaron a ARCA.";
  }
  if (hayFallidosParaReintentar.value) {
    return "Revisar fallidos antes de decidir si corresponde reintentar.";
  }
  if (loteCerrado.value) {
    return "Consultar el resultado o descargar resguardos disponibles.";
  }
  return "Revisar estado, detalle y acciones disponibles del lote.";
});

const fechasEmisionValidas = computed(() => {
  return (loteActual.value?.fechas_emision_validas || []).map((fecha) =>
    formatDate(fecha),
  );
});

const puntosVentaValidos = computed(() => {
  return [...(loteActual.value?.puntos_venta_validos || [])].sort(
    (a, b) => a - b,
  );
});

const confirmacionFechaFiscalLote = computed(() => {
  return loteActual.value?.confirmacion_fecha_fiscal || "";
});

const resumenFechasConfirmacion = computed(() => {
  if (fechasEmisionValidas.value.length === 0) return "sin fecha definida";
  return fechasEmisionValidas.value.join(", ");
});

const resumenPuntosVentaConfirmacion = computed(() => {
  if (puntosVentaValidos.value.length === 0) return "";
  return ` para los puntos de venta ${puntosVentaValidos.value
    .map((punto) => String(punto).padStart(4, "0"))
    .join(", ")}`;
});

const mensajeConfirmacionFechaFiscalLote = computed(() => {
  return (
    loteActual.value?.mensaje_confirmacion_fecha_fiscal ||
    `Está seguro que quiere emitir comprobantes con fecha ${resumenFechasConfirmacion.value}${resumenPuntosVentaConfirmacion.value}? Recuerde que luego no podrá emitir comprobantes con fecha anterior para ese mismo punto de venta.`
  );
});

const confirmacionReintentoFallidos = computed(() => {
  return loteActual.value?.confirmacion_reintento_fallidos || "";
});

const mensajeConfirmacionReintentoFallidos = computed(() => {
  const mensaje = loteActual.value?.mensaje_confirmacion_reintento_fallidos ||
    "¿Está seguro que quiere reintentar los comprobantes fallidos? Recuerde que una emisión autorizada por ARCA no se puede deshacer.";
  return `${mensaje} ${alcanceReintento.value}`;
});

const mensajeConfirmacionCompactar = computed(() => {
  return (
    "Al compactar se eliminará el detalle original por fila del Excel para ahorrar espacio. " +
    "Se conservarán el resumen del lote, los comprobantes agrupados, los CAE, los comprobantes emitidos y la auditoría. " +
    "Después no podrás descargar el archivo observado de este lote."
  );
});

const paginaGruposInicio = computed(() => {
  if (gruposLoteTotal.value === 0) return 0;
  return (gruposLotePage.value - 1) * gruposLotePerPage.value + 1;
});

const paginaGruposFin = computed(() =>
  Math.min(
    gruposLotePage.value * gruposLotePerPage.value,
    gruposLoteTotal.value,
  ),
);

const resumenPaginacionGrupos = computed(() => {
  if (gruposLoteTotal.value === 0) {
    return "No hay comprobantes para el filtro seleccionado.";
  }
  return `Mostrando ${formatearNumero(paginaGruposInicio.value)} a ${formatearNumero(paginaGruposFin.value)} de ${formatearNumero(gruposLoteTotal.value)} comprobantes.`;
});

const formatDateTime = (value: string | null) => {
  if (!value) return "Sin iniciar";
  return (
    formatearFechaHoraArgentina(value, { interpretarSinZonaComoUtc: true }) ||
    "Fecha y hora no disponibles"
  );
};

const formatDate = (value: string | null) => value ? formatearFecha(value) : "-";

const formatMoney = formatearMoneda;

const formatImportesDuplicados = (value: DuplicadosImportes | undefined) => {
  if (!value) return "importes con moneda no acreditada";
  const lines = value.por_moneda.map((item) => {
    const match = item.importe.match(/^(-?)(\d+)\.(\d{2})$/);
    const amount = match
      ? `${match[1]}${match[2].replace(/\B(?=(\d{3})+(?!\d))/g, ".")},${match[3]}`
      : "importe no disponible";
    const prefix = item.moneda === "PES" ? "$" : item.moneda;
    return `${prefix} ${amount} en ${formatearNumero(item.cantidad)} comprobante${item.cantidad === 1 ? "" : "s"}`;
  });
  if (value.cantidad_sin_moneda_acreditada > 0) {
    lines.push(`${formatearNumero(value.cantidad_sin_moneda_acreditada)} sin moneda acreditada`);
  }
  return lines.length ? lines.join("; ") : "sin importes afectados";
};

const pluralizar = (cantidad: number, singular: string, plural: string) => {
  return `${formatearNumero(cantidad)} ${cantidad === 1 ? singular : plural}`;
};

// Al cerrar una verificación, los grupos sin enviar pasan a "fallido".
// No arrastrar cantidades históricas si hubo otro reintento o resolución.
const sinEnviarAlCierre = (lote: LoteComprobante) => {
  const cierre = lote.metadata_json?.verificacion_final as
    VerificacionLote | undefined;
  if (
    !cierre ||
    !Number.isInteger(cierre.operacion_id) ||
    cierre.operacion_id !== lote.metadata_json?.operacion_idempotente_id ||
    cierre.pendientes !== 0 ||
    cierre.autorizados !== lote.grupos_emitidos ||
    !Number.isInteger(cierre.sin_enviar) ||
    cierre.sin_enviar < 1 ||
    cierre.sin_enviar > lote.grupos_fallidos ||
    cierre.sin_enviar + cierre.rechazados !== lote.grupos_fallidos
  )
    return 0;
  return cierre.sin_enviar;
};

const origenRemanente = computed(() => {
  const lote = loteActual.value;
  if (!lote || lote.compactado_at) return null;
  if (lote.verificacion) {
    return lote.verificacion.sin_enviar > 0 ? lote.verificacion.operacion_id : null;
  }
  const cierre = lote.metadata_json?.verificacion_final as VerificacionLote | undefined;
  return cierre && ["fallido", "autorizado_parcial"].includes(lote.estado) &&
    cierre.operacion_id === lote.metadata_json?.operacion_idempotente_id &&
    Number.isSafeInteger(cierre.operacion_id) && cierre.pendientes === 0 &&
    cierre.sin_enviar > 0 && cierre.sin_enviar <= lote.grupos_fallidos
    ? cierre.operacion_id : null;
});

const alcanceReintento = computed(() => {
  const lote = loteActual.value;
  if (!lote || !origenRemanente.value)
    return "El reintento incluye todos los fallidos habilitados del lote, incluso los de otras páginas.";
  const cantidad = sinEnviarAlCierre(lote);
  if (!cantidad)
    return "El reintento abarca todas las páginas y puede incluir comprobantes sin enviar y fallidos.";
  const otros = lote.grupos_fallidos - cantidad;
  return "El reintento abarca todas las páginas del lote e incluye " +
    formatearNumero(cantidad) + " sin enviar" +
    (otros ? " y " + pluralizar(otros, "fallido", "fallidos") : "") + ".";
});

const etiquetaReintento = computed(() =>
  origenRemanente.value ? "Reintentar todo el conjunto" : "Reintentar fallidos",
);

const resumenVerificacion = (v: VerificacionLote) =>
  [
    pluralizar(v.autorizados, "emitido", "emitidos"),
    pluralizar(v.pendientes, "pendiente de verificación", "pendientes de verificación"),
    formatearNumero(v.sin_enviar) + " sin enviar",
    v.rechazados && pluralizar(v.rechazados, "rechazado", "rechazados"),
  ].filter(Boolean).join(" · ");

const resultadoVisible = computed<{
  tipo: "success" | "warning" | "error" | "info";
  titulo: string;
  detalle: string;
} | null>(() => {
  const lote = loteActual.value;
  if (!lote || esEstadoLoteActivo(lote.estado)) return null;
  if (lote.bloqueo_emision) {
    return {
      tipo: "warning",
      titulo: "Emisión pendiente",
      detalle: lote.bloqueo_emision,
    };
  }
  const emitidos = pluralizar(lote.grupos_emitidos, "emitido", "emitidos");
  const sinEnviar = sinEnviarAlCierre(lote);
  const fallidos = lote.grupos_fallidos - sinEnviar;
  const noEmitidos = [
    fallidos && pluralizar(fallidos, "fallido", "fallidos"),
    sinEnviar && formatearNumero(sinEnviar) + " sin enviar",
  ];
  const observados = pluralizar(
    lote.grupos_con_error,
    "observado",
    "observados",
  );
  if (lote.estado === "requiere_reconciliacion") {
    const v = lote.verificacion;
    return {
      tipo: "warning",
      titulo: v
        ? "Emisión sin confirmar en esta operación"
        : "Emisión sin confirmar",
      detalle: v
        ? resumenVerificacion(v)
        : lote.mensaje_resumen ||
          "ARCA pudo haber autorizado comprobantes. Verificá el resultado.",
    };
  }
  if (lote.estado === "fallido") {
    return {
      tipo: "error",
      titulo: "No se emitió ningún comprobante",
      detalle: [emitidos, ...noEmitidos].filter(Boolean).join(" · "),
    };
  }
  if (lote.estado === "con_errores") {
    return {
      tipo: "warning",
      titulo: "Corregí el archivo antes de emitir",
      detalle: [observados, lote.mensaje_resumen].filter(Boolean).join(" · "),
    };
  }
  if (lote.estado === "completado") {
    return { tipo: "success", titulo: "Emisión completa", detalle: emitidos };
  }
  if (lote.estado === "autorizado_parcial" || loteCerrado.value) {
    return {
      tipo: loteCerrado.value ? "info" : "warning",
      titulo: loteCerrado.value ? "Lote cerrado" : "Emisión parcial",
      detalle: [
        emitidos,
        lote.grupos_reconciliados_externos &&
          pluralizar(
            lote.grupos_reconciliados_externos,
            "emitido fuera de FactuFlow",
            "emitidos fuera de FactuFlow",
          ),
        ...noEmitidos,
        lote.grupos_con_error && observados,
        lote.grupos_validos &&
          formatearNumero(lote.grupos_validos) + " sin emitir",
        lote.grupos_descartados &&
          pluralizar(lote.grupos_descartados, "descartado", "descartados"),
      ]
        .filter(Boolean)
        .join(" · "),
    };
  }
  return null;
});

const resumenPrincipalLote = (lote: LoteComprobante) => {
  if (lote.estado === "requiere_reconciliacion") {
    const verificacion =
      loteActual.value?.id === lote.id ? loteActual.value.verificacion : null;
    if (verificacion) {
      return formatearNumero(verificacion.pendientes) + " por verificar";
    }
    // La lista no incluye los grupos inciertos como contador independiente.
    const pendientes =
      lote.total_grupos -
      lote.grupos_emitidos -
      lote.grupos_reconciliados_externos -
      lote.grupos_descartados;
    return pendientes > 0
      ? pluralizar(pendientes, "pendiente", "pendientes")
      : "Sin confirmar";
  }
  if (lote.estado === "con_errores" && lote.grupos_con_error > 0) {
    return pluralizar(lote.grupos_con_error, "observado", "observados");
  }
  if (lote.estado === "fallido" && lote.grupos_fallidos > 0) {
    return pluralizar(lote.grupos_fallidos, "fallido", "fallidos");
  }
  if (lote.estado === "autorizado_parcial") {
    const pendientes =
      lote.grupos_validos + lote.grupos_con_error + lote.grupos_fallidos;
    if (pendientes > 0) {
      return pluralizar(pendientes, "pendiente", "pendientes");
    }
  }
  if (lote.estado === "cerrado_con_descartes" && lote.grupos_descartados > 0) {
    return pluralizar(lote.grupos_descartados, "descartado", "descartados");
  }
  if (
    lote.estado === "cerrado_reconciliado" &&
    lote.grupos_reconciliados_externos > 0
  ) {
    return pluralizar(
      lote.grupos_reconciliados_externos,
      "externo",
      "externos",
    );
  }
  if (lote.estado === "completado" && lote.grupos_emitidos > 0) {
    return pluralizar(lote.grupos_emitidos, "emitido", "emitidos");
  }
  if (lote.grupos_validos > 0) {
    if (
      lote.id === loteActual.value?.id &&
      (loteActual.value.bloqueo_emision || requiereRevisionDuplicados(loteActual.value.control_duplicados))
    ) {
      return pluralizar(
        lote.grupos_validos,
        "comprobante validado",
        "comprobantes validados",
      );
    }
    return pluralizar(lote.grupos_validos, "listo", "listos");
  }
  if (lote.grupos_con_error > 0) {
    return pluralizar(lote.grupos_con_error, "observado", "observados");
  }
  if (lote.grupos_fallidos > 0) {
    return pluralizar(lote.grupos_fallidos, "fallido", "fallidos");
  }
  if (lote.grupos_emitidos > 0) {
    return pluralizar(lote.grupos_emitidos, "emitido", "emitidos");
  }
  if (lote.grupos_reconciliados_externos > 0) {
    return pluralizar(
      lote.grupos_reconciliados_externos,
      "externo",
      "externos",
    );
  }
  if (lote.grupos_descartados > 0) {
    return pluralizar(lote.grupos_descartados, "descartado", "descartados");
  }
  return pluralizar(lote.total_grupos, "comprobante", "comprobantes");
};

const formatConcepto = (value: number | null) => {
  if (value === 1) return "Productos";
  if (value === 2) return "Servicios";
  if (value === 3) return "Productos y servicios";
  return "-";
};

const descripcionFacturada = (grupo: LoteComprobanteGrupoDetalle) => {
  return grupo.descripcion_facturada?.trim() || "-";
};

const crearIdempotencyKey = (): string => {
  if (window.crypto?.randomUUID) {
    return window.crypto.randomUUID();
  }
  return `ff-${Date.now()}-${Math.random().toString(16).slice(2)}`;
};

const obtenerIdempotencyKeyProcesar = (): string => {
  if (!idempotencyKeyProcesar.value) {
    idempotencyKeyProcesar.value = crearIdempotencyKey();
  }
  return idempotencyKeyProcesar.value;
};

const obtenerIdempotencyKeyReintentar = (): string => {
  if (!idempotencyKeyReintentar.value) {
    idempotencyKeyReintentar.value = crearIdempotencyKey();
  }
  return idempotencyKeyReintentar.value;
};

const resetearIdempotencyKeyProcesar = () => {
  idempotencyKeyProcesar.value = null;
  confirmacionDuplicadoProcesar.value = null;
  confirmacionFiscalProcesarVigente.value = false;
};

const resetearIdempotencyKeyReintentar = () => {
  intentoRemanente = null;
  idempotencyKeyReintentar.value = null;
  confirmacionDuplicadoReintentar.value = null;
  confirmacionFiscalReintentarVigente.value = false;
};

const resetearConfirmacionDuplicadoPendiente = () => {
  origenFocoDialogoDuplicados = null;
  mostrarConfirmacionDuplicadoLogico.value = false;
  confirmacionDuplicadoPendiente.value = null;
  controlDuplicadosDialogo.value = null;
  aceptacionDuplicadoPendiente.value = null;
  detalleCoincidencias.value = null;
  loadingDetalleCoincidencias.value = false;
  detalleCoincidenciasRequestId += 1;
};

const registrarOrigenFocoDialogoDuplicados = (event?: Event) => {
  const elemento = event?.currentTarget;
  const empresaId = empresaActivaId.value;
  const loteId = loteActual.value?.id;
  origenFocoDialogoDuplicados =
    elemento instanceof HTMLButtonElement && empresaId && loteId
      ? { elemento, empresaId, loteId }
      : null;
};

const volverARevisarDuplicados = () => {
  const origen = origenFocoDialogoDuplicados;
  resetearConfirmacionDuplicadoPendiente();
  if (!origen) return;
  void nextTick(() => {
    const conservaContexto =
      empresaActivaId.value === origen.empresaId &&
      loteActual.value?.id === origen.loteId;
    const hayOtroDialogo =
      mostrarConfirmacionFechaFiscal.value ||
      mostrarConfirmacionReintentoFallidos.value ||
      mostrarConfirmacionCompactar.value ||
      mostrarConfirmacionDuplicadoLogico.value;
    if (
      conservaContexto &&
      !hayOtroDialogo &&
      origen.elemento.isConnected &&
      !origen.elemento.disabled &&
      document.activeElement === document.body
    ) {
      origen.elemento.focus();
    }
  });
};

const limpiarConfiguracionLote = () => {
  formatoSeleccionadoId.value = "";
  formatoAplicadoPorPerfilId.value = null;
  puntoVentaModo.value = "archivo";
  puntoVentaNumero.value = "";
  conceptoModo.value = "";
  descripcionItemModo.value = "";
  descripcionItemFija.value = "";
  fechaEmisionModo.value = "";
  fechaEmisionFija.value = "";
  fechaServicioDesdeModo.value = "";
  fechaServicioDesdeFija.value = "";
  fechaServicioHastaModo.value = "";
  fechaServicioHastaFija.value = "";
  fechaVtoPagoModo.value = "";
  fechaVtoPagoFija.value = "";
};

const aplicarPerfilCargaMasiva = (
  perfil: PerfilCargaMasiva,
  mostrarAviso = true,
) => {
  aplicandoPerfil.value = true;
  const perfilAplicadoLote = resolverPerfilCargaMasiva(perfil);
  perfilSeleccionadoId.value = perfil.id;
  perfilAplicadoId.value = perfil.id;
  formatoAplicadoPorPerfilId.value =
    Number(perfilAplicadoLote.formatoVersionId || 0) || null;
  formatoSeleccionadoId.value = perfilAplicadoLote.formatoVersionId || "";
  puntoVentaModo.value = perfilAplicadoLote.opciones.punto_venta_modo;
  puntoVentaNumero.value = perfilAplicadoLote.opciones.punto_venta_numero || "";
  conceptoModo.value = perfilAplicadoLote.opciones.concepto_modo;
  descripcionItemModo.value = perfilAplicadoLote.opciones.descripcion_item_modo;
  descripcionItemFija.value =
    perfilAplicadoLote.opciones.descripcion_item_fija || "";
  fechaEmisionModo.value = perfilAplicadoLote.opciones.fecha_emision_modo;
  fechaEmisionFija.value = perfilAplicadoLote.opciones.fecha_emision_fija || "";
  fechaServicioDesdeModo.value =
    perfilAplicadoLote.opciones.fecha_servicio_desde_modo;
  fechaServicioDesdeFija.value =
    perfilAplicadoLote.opciones.fecha_servicio_desde_fija || "";
  fechaServicioHastaModo.value =
    perfilAplicadoLote.opciones.fecha_servicio_hasta_modo;
  fechaServicioHastaFija.value =
    perfilAplicadoLote.opciones.fecha_servicio_hasta_fija || "";
  fechaVtoPagoModo.value = perfilAplicadoLote.opciones.fecha_vto_pago_modo;
  fechaVtoPagoFija.value =
    perfilAplicadoLote.opciones.fecha_vto_pago_fija || "";
  configuracionModificada.value = false;
  window.setTimeout(() => {
    aplicandoPerfil.value = false;
  });

  if (mostrarAviso) {
    showInfo(
      "Perfil de carga masiva aplicado",
      "La configuración quedó completa en pantalla y puedes editarla antes de validar.",
    );
  }
};

const aplicarPerfilInicial = () => {
  if (perfilesCargaMasiva.value.length === 0 || perfilAplicadoId.value) return;
  const perfil = seleccionarPerfilInicial(perfilesCargaMasiva.value);
  if (perfil) {
    aplicarPerfilCargaMasiva(perfil, false);
  }
};

const handlePerfilSeleccionado = () => {
  const perfilId = Number(perfilSeleccionadoId.value || 0);
  if (!perfilId) {
    perfilAplicadoId.value = null;
    formatoAplicadoPorPerfilId.value = null;
    configuracionModificada.value = false;
    limpiarConfiguracionLote();
    return;
  }
  const perfil = perfilesCargaMasiva.value.find((item) => item.id === perfilId);
  if (perfil) {
    aplicarPerfilCargaMasiva(perfil);
  }
};

const usarFormatoSugerido = () => {
  formatoSeleccionadoId.value =
    candidatoPrincipal.value?.formato_version_id || "";
  formatoAplicadoPorPerfilId.value = null;
};

const usarFormatoDelPerfil = () => {
  formatoSeleccionadoId.value = formatoAplicadoPorPerfilId.value || "";
};

const triggerFileSelection = () => {
  fileInputRef.value?.click();
};

const handleArchivoSeleccionado = (event: Event) => {
  const target = event.target as HTMLInputElement;
  deteccionFormatoRequestId += 1;
  archivoSeleccionado.value = target.files?.[0] || null;
  operacionDuplicadosRequestId += 1;
  deteccionFormato.value = null;
  resetearIdempotencyKeyProcesar();
  resetearIdempotencyKeyReintentar();
  resetearConfirmacionDuplicadoPendiente();
  if (perfilAplicado.value) {
    aplicarPerfilCargaMasiva(perfilAplicado.value, false);
  } else {
    limpiarConfiguracionLote();
  }
};

const downloadBlob = (blob: Blob, filename: string) => {
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.URL.revokeObjectURL(url);
};

const cargarLotes = async (silent = false): Promise<boolean> => {
  const empresaId = empresaActivaId.value;
  if (!empresaId || componenteDesmontado) return false;
  if (!silent) {
    loadingLotes.value = true;
  }

  try {
    const nuevosLotes = await lotesComprobantesService.listar();
    if (componenteDesmontado || empresaActivaId.value !== empresaId) {
      return false;
    }
    lotes.value = nuevosLotes;
    return true;
  } catch (error: any) {
    if (componenteDesmontado || empresaActivaId.value !== empresaId) {
      return false;
    }
    showError(
      "No se pudieron cargar los lotes",
      error.response?.data?.detail || "Revisa tu sesion o intenta nuevamente.",
    );
    return false;
  } finally {
    if (
      !silent &&
      !componenteDesmontado &&
      empresaActivaId.value === empresaId
    ) {
      loadingLotes.value = false;
    }
  }
};
const cargarFormatosImportacion = async () => {
  const empresaId = empresaActivaId.value;
  const requestId = ++formatosImportacionRequestId;
  const sigueVigente = () =>
    !componenteDesmontado &&
    empresaActivaId.value === empresaId &&
    requestId === formatosImportacionRequestId;

  formatosImportacion.value = [];
  if (!empresaId || componenteDesmontado) return;

  try {
    const nuevosFormatos = await formatosImportacionService.listar();
    if (!sigueVigente()) return;
    formatosImportacion.value = nuevosFormatos;
  } catch (error: any) {
    if (!sigueVigente()) return;
    showError(
      "No se pudieron cargar los formatos",
      error.response?.data?.detail ||
        "Revisa tu sesion antes de validar archivos externos.",
    );
  }
};

const cargarPerfilesCargaMasiva = async () => {
  const empresaId = empresaActivaId.value;
  const requestId = ++perfilesCargaMasivaRequestId;
  const sigueVigente = () =>
    !componenteDesmontado &&
    empresaActivaId.value === empresaId &&
    requestId === perfilesCargaMasivaRequestId;

  perfilesCargaMasiva.value = [];
  if (!empresaId || componenteDesmontado) {
    loadingPerfiles.value = false;
    return;
  }

  loadingPerfiles.value = true;
  try {
    const nuevosPerfiles = await perfilesCargaMasivaService.listar();
    if (!sigueVigente()) return;
    perfilesCargaMasiva.value = nuevosPerfiles;
    aplicarPerfilInicial();
  } catch (error: any) {
    if (!sigueVigente()) return;
    showError(
      "No se pudieron cargar los perfiles de carga masiva",
      error.response?.data?.detail ||
        "Revisa tu sesion antes de validar archivos.",
    );
  } finally {
    if (sigueVigente()) {
      loadingPerfiles.value = false;
    }
  }
};

const cargarPuntosVenta = async () => {
  const empresaId = empresaActivaId.value;
  const requestId = ++puntosVentaRequestId;
  const sigueVigente = () =>
    !componenteDesmontado &&
    empresaActivaId.value === empresaId &&
    requestId === puntosVentaRequestId;

  puntosVenta.value = [];
  if (!empresaId || componenteDesmontado) return;

  try {
    await puntosVentaStore.prepareForSelection();
    if (!sigueVigente()) return;
    puntosVenta.value = [...puntosVentaStore.puntosVenta];
  } catch (error: any) {
    if (!sigueVigente()) return;
    showError(
      "No se pudieron cargar los puntos de venta",
      error.response?.data?.detail ||
        "Revisa Puntos de venta antes de validar archivos.",
    );
  }
};

const detectarFormatoArchivo = async (archivo: File) => {
  if (!empresaActivaId.value) {
    showWarning(
      "Emisor activo requerido",
      "Selecciona un emisor antes de analizar los encabezados del Excel.",
    );
    return;
  }

  const requestId = ++deteccionFormatoRequestId;
  const sigueVigente = () =>
    requestId === deteccionFormatoRequestId &&
    archivoSeleccionado.value === archivo;

  detectandoFormato.value = true;
  try {
    if (formatosImportacion.value.length === 0) {
      await cargarFormatosImportacion();
      if (!sigueVigente()) return;
    }
    const resultado = await formatosImportacionService.detectar(archivo);
    if (!sigueVigente()) return;
    deteccionFormato.value = resultado;
    if (!formatoAplicadoPorPerfilId.value) {
      formatoSeleccionadoId.value = resultado.formato_sugerido_version_id || "";
    }

    if (resultado.candidatos.length === 0) {
      showWarning(
        "Formato no reconocido",
        "El sistema no encontro un formato confiable. Selecciona uno antes de validar.",
      );
    }
  } catch (error: any) {
    if (!sigueVigente()) return;
    deteccionFormato.value = null;
    formatoSeleccionadoId.value = "";
    showError(
      "No se pudo detectar el formato",
      error.response?.data?.detail ||
        "Puedes seleccionar un formato manualmente e intentar validar.",
    );
  } finally {
    if (sigueVigente()) {
      detectandoFormato.value = false;
    }
  }
};

const extraerDetalleError = (error: any): string | null => {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }

  if (detail && typeof detail === "object") {
    const mensaje = detail.mensaje || detail.message || detail.detail;
    if (typeof mensaje === "string" && mensaje.trim()) {
      return mensaje;
    }
  }

  return null;
};

const esErrorSeguimientoTemporal = (error: any): boolean => {
  const status = Number(error?.response?.status ?? 0);
  if (status >= 500 || status === 408 || status === 429) {
    return true;
  }

  if (!error?.response) {
    return true;
  }

  const code = typeof error?.code === "string" ? error.code.toUpperCase() : "";
  const message =
    typeof error?.message === "string" ? error.message.toLowerCase() : "";
  return (
    ["ECONNABORTED", "ETIMEDOUT", "ERR_NETWORK"].includes(code) ||
    message.includes("timeout") ||
    message.includes("network")
  );
};

const mensajeErrorDetalleLote = (error: any): string =>
  extraerDetalleError(error) ||
  (esErrorSeguimientoTemporal(error)
    ? "No pudimos actualizar el detalle del lote. El lote puede seguir procesándose; intentá refrescar el estado antes de volver a operar."
    : "Intentá cambiar de página o abrir el lote nuevamente.");

const mensajeErrorSeguimientoLote = (error: any): string =>
  extraerDetalleError(error) ||
  (esErrorSeguimientoTemporal(error)
    ? "No pudimos actualizar el seguimiento. El lote puede seguir existiendo o procesándose; no vuelvas a emitirlo hasta refrescar el estado o reconciliarlo."
    : "No se encontró el lote para el emisor activo. Verificá el emisor seleccionado antes de volver a abrirlo.");

const cargarGruposLote = async (
  loteId: number,
  page = gruposLotePage.value,
  silent = false,
): Promise<boolean> => {
  const empresaId = empresaActivaId.value;
  const requestId = ++gruposLoteRequestId;
  const sigueVigente = () =>
    !componenteDesmontado &&
    empresaActivaId.value === empresaId &&
    loteActual.value?.id === loteId &&
    requestId === gruposLoteRequestId;

  if (!empresaId || componenteDesmontado) return false;
  try {
    if (!silent) {
      loadingGruposLote.value = true;
    }
    const estado =
      typeof grupoEstadoFiltro.value === "string" && grupoEstadoFiltro.value
        ? grupoEstadoFiltro.value
        : null;
    const pagina = await lotesComprobantesService.obtenerGrupos(loteId, {
      page,
      perPage: gruposLotePerPage.value,
      estado,
    });
    if (!sigueVigente()) return false;
    gruposLote.value = pagina.items;
    gruposLotePage.value = pagina.page;
    gruposLotePerPage.value = pagina.per_page;
    gruposLoteTotal.value = pagina.total;
    gruposLoteTotalPages.value = pagina.total_pages;
    return true;
  } catch (error: any) {
    if (!sigueVigente()) return false;
    showError("No se pudo cargar el detalle", mensajeErrorDetalleLote(error));
    return false;
  } finally {
    if (!silent && sigueVigente()) {
      loadingGruposLote.value = false;
    }
  }
};
watch(
  [
    empresaActivaId,
    () => loteActual.value?.id,
    () => loteActual.value?.verificacion?.operacion_id,
  ],
  () => {
    siguienteVerificacion.value = null;
  },
);
const cargarDetalleLote = async (
  loteId: number,
  silent = false,
): Promise<boolean> => {
  const empresaId = empresaActivaId.value;
  const requestId = ++detalleLoteRequestId;
  gruposLoteRequestId += 1;
  const sigueVigente = () =>
    !componenteDesmontado &&
    empresaActivaId.value === empresaId &&
    requestId === detalleLoteRequestId;

  if (!empresaId || componenteDesmontado) return false;
  try {
    if (!silent) {
      loadingLotes.value = true;
    }
    const esNuevoLote = loteActual.value?.id !== loteId;
    if (esNuevoLote) {
      operacionDuplicadosRequestId += 1;
      gruposLote.value = [];
      gruposLotePage.value = 1;
      gruposLoteTotal.value = 0;
      gruposLoteTotalPages.value = 0;
      grupoEstadoFiltro.value = "";
      resetearIdempotencyKeyProcesar();
      resetearIdempotencyKeyReintentar();
      resetearConfirmacionDuplicadoPendiente();
    }
    const controlAnterior = loteActual.value?.control_duplicados;
    const resumen = await lotesComprobantesService.obtenerResumen(loteId);
    if (!sigueVigente()) return false;
    if (!esNuevoLote && controlAnterior) {
      const cambioMaterial =
        controlAnterior.datos_hash !== resumen.control_duplicados.datos_hash ||
        controlAnterior.seleccion_hash !==
          resumen.control_duplicados.seleccion_hash;
      const cambioEvidencia =
        controlAnterior.evidencia_id !==
        resumen.control_duplicados.evidencia_id;
      if (cambioMaterial) {
        resetearIdempotencyKeyProcesar();
        resetearIdempotencyKeyReintentar();
      } else if (cambioEvidencia) {
        confirmacionDuplicadoProcesar.value = null;
        confirmacionDuplicadoReintentar.value = null;
      }
      if (cambioMaterial || cambioEvidencia) {
        resetearConfirmacionDuplicadoPendiente();
      }
    }
    loteActual.value = resumen;
    await cargarGruposLote(
      loteId,
      esNuevoLote ? 1 : gruposLotePage.value,
      true,
    );
    return sigueVigente();
  } catch (error: any) {
    if (!sigueVigente()) return false;
    showError(
      "No se pudo actualizar el seguimiento del lote",
      mensajeErrorSeguimientoLote(error),
    );
    return false;
  } finally {
    if (!silent && sigueVigente()) {
      loadingLotes.value = false;
    }
  }
};
const cambiarPaginaGrupos = async (page: number) => {
  if (!loteActual.value || page === gruposLotePage.value) return;
  await cargarGruposLote(loteActual.value.id, page);
};

const cambiarFiltroGrupos = async (value?: string | number) => {
  if (value !== undefined) {
    grupoEstadoFiltro.value = value;
  }
  if (!loteActual.value) return;
  gruposLotePage.value = 1;
  await cargarGruposLote(loteActual.value.id, 1);
};

const descargarPlantilla = async () => {
  if (!empresaActiva.value) {
    showWarning(
      "Emisor activo requerido",
      "Selecciona una empresa antes de descargar la plantilla.",
    );
    return;
  }

  descargandoPlantilla.value = true;
  try {
    const plantilla = plantillaSeleccionada.value;
    if (formatoSeleccionadoId.value && !plantilla) {
      showError(
        "Plantilla no disponible",
        "El perfil apunta a una versión de plantilla que ya no está vigente. Actualiza el perfil o elegí una plantilla vigente antes de descargar.",
      );
      return;
    }
    const archivo = plantilla
      ? await formatosImportacionService.descargar(plantilla.id)
      : await lotesComprobantesService.descargarPlantilla();
    const filename = plantilla
      ? `plantilla-${plantilla.nombre.replace(/\W+/g, "-").toLowerCase()}.xlsx`
      : `factuflow-lote-${empresaActiva.value.cuit}.xlsx`;
    downloadBlob(archivo, filename);
    showSuccess(
      "Plantilla lista",
      plantilla
        ? `Descargaste la plantilla ${plantilla.nombre}.`
        : "Completá una fila por ítem y repetí los datos del comprobante en todas las filas del mismo comprobante_ref.",
    );
  } catch (error: any) {
    showError(
      "No se pudo descargar la plantilla",
      error.response?.data?.detail || "Intenta nuevamente en unos segundos.",
    );
  } finally {
    descargandoPlantilla.value = false;
  }
};

const validarArchivo = async () => {
  if (!puedeValidar.value || !archivoSeleccionado.value) {
    showWarning(
      "Archivo requerido",
      "Selecciona primero un Excel de lote o un archivo externo con formato definido.",
    );
    return;
  }

  const solicitud = ++validacionRequestId;
  const vigente = () =>
    !componenteDesmontado && solicitud === validacionRequestId;
  validandoArchivo.value = true;
  try {
    const resultado = await lotesComprobantesService.validar(
      archivoSeleccionado.value,
      Number(formatoSeleccionadoId.value || 0) || null,
      opcionesFechas.value,
      perfilAplicadoId.value,
    );
    if (!vigente()) return;
    await cargarLotes(true);
    if (!vigente()) return;
    const actualizado = await cargarDetalleLote(resultado.lote.id, true);
    if (!actualizado || !vigente()) return;
    if (
      resultado.puede_emitirse === false ||
      loteActual.value?.bloqueo_emision
    ) {
      showWarning(
        resultado.lote.estado === "con_errores"
          ? "Archivo con observaciones"
          : "Emisión pendiente",
        loteActual.value?.bloqueo_emision || resultado.mensaje,
      );
      return;
    }
    showSuccess(
      "Archivo validado",
      presentarMensajeValidacion(resultado.mensaje),
    );

    if (resultado.requiere_background) {
      showInfo(
        "Lote grande detectado",
        "Como supera el límite síncrono, la emisión se ejecutará en segundo plano cuando la confirmes.",
      );
    }
  } catch (error: any) {
    if (!vigente()) return;
    showError(
      "No se pudo validar el archivo",
      detalleErrorComoTexto(
        error.response?.data?.detail,
        "Revisá la plantilla y volvé a intentarlo.",
      ),
    );
  } finally {
    if (vigente()) validandoArchivo.value = false;
  }
};

interface ContextoSolicitudDuplicados {
  requestId: number;
  empresaId: number;
  loteId: number;
  accion: AccionDuplicados;
  origen: number | null;
  datosHash: string;
  seleccionHash: string;
}

const crearContextoSolicitudDuplicados = (
  accion: AccionDuplicados,
): ContextoSolicitudDuplicados | null => {
  const lote = loteActual.value;
  const empresaId = empresaActivaId.value;
  if (!lote || !empresaId) return null;
  return {
    requestId: ++operacionDuplicadosRequestId,
    empresaId,
    loteId: lote.id,
    accion,
    origen: origenRemanente.value,
    datosHash: lote.control_duplicados.datos_hash,
    seleccionHash: lote.control_duplicados.seleccion_hash,
  };
};

const contextoSolicitudDuplicadosVigente = (
  contexto: ContextoSolicitudDuplicados,
) =>
  !componenteDesmontado &&
  contexto.requestId === operacionDuplicadosRequestId &&
  (contexto.accion !== "remanente" || contexto.origen === origenRemanente.value) &&
  empresaActivaId.value === contexto.empresaId &&
  loteActual.value?.id === contexto.loteId &&
  loteActual.value.control_duplicados.datos_hash === contexto.datosHash &&
  loteActual.value.control_duplicados.seleccion_hash === contexto.seleccionHash;

const esControlDuplicadosV2 = (
  value: unknown,
): value is ControlDuplicadosLote =>
  Boolean(
    value &&
    typeof value === "object" &&
    (value as { version?: unknown }).version === "duplicados_lotes/v2",
  );

const actualizarControlDuplicadosActual = (control: ControlDuplicadosLote) => {
  if (!loteActual.value) return;
  loteActual.value = { ...loteActual.value, control_duplicados: control };
  controlDuplicadosDialogo.value = control;
  detalleCoincidencias.value = null;
};

const prepararConfirmacionDuplicadoLogico = (
  error: any,
  contexto: ContextoSolicitudDuplicados | null,
) => {
  if (!contexto || !contextoSolicitudDuplicadosVigente(contexto)) return false;
  const detail = error.response?.data?.detail as
    DuplicadosErrorDetail | undefined;
  if (
    !detail ||
    !["duplicado_logico_lote", "duplicado_operacion_en_curso"].includes(
      detail.categoria_error || "",
    ) ||
    !esControlDuplicadosV2(detail.control_duplicados)
  ) {
    return false;
  }

  const acceptanceCandidate =
    typeof detail.aceptacion_id === "string"
      ? detail.aceptacion_id
      : detail.confirmacion_duplicado_logico;
  const acceptanceId =
    detail.categoria_error === "duplicado_logico_lote" &&
    typeof acceptanceCandidate === "string" &&
    acceptanceCandidate.startsWith("v2.")
      ? acceptanceCandidate
      : null;

  actualizarControlDuplicadosActual(detail.control_duplicados);
  confirmacionDuplicadoPendiente.value = contexto.accion;
  aceptacionDuplicadoPendiente.value = acceptanceId;
  mostrarConfirmacionDuplicadoLogico.value = true;
  return true;
};

const abrirRevisionDuplicadosResumen = (event?: Event) => {
  const control = loteActual.value?.control_duplicados;
  if (!control || control.estado === "sin_coincidencias") return;
  registrarOrigenFocoDialogoDuplicados(event);
  confirmacionDuplicadoPendiente.value = null;
  aceptacionDuplicadoPendiente.value = null;
  controlDuplicadosDialogo.value = control;
  detalleCoincidencias.value = null;
  mostrarConfirmacionDuplicadoLogico.value = true;
};

const cargarDetalleCoincidencias = async (page = 1) => {
  const loteId = loteActual.value?.id;
  const empresaId = empresaActivaId.value;
  const evidenciaId = controlDuplicadosDialogo.value?.evidencia_id;
  if (!loteId || !empresaId || !evidenciaId) return;
  const requestId = ++detalleCoincidenciasRequestId;
  const sigueVigente = () =>
    !componenteDesmontado &&
    requestId === detalleCoincidenciasRequestId &&
    empresaActivaId.value === empresaId &&
    loteActual.value?.id === loteId &&
    controlDuplicadosDialogo.value?.evidencia_id === evidenciaId;

  loadingDetalleCoincidencias.value = true;
  try {
    const resultado = await lotesComprobantesService.obtenerCoincidencias(
      loteId,
      { evidenciaId, page, perPage: 50 },
    );
    if (!sigueVigente()) return;
    detalleCoincidencias.value = resultado;
  } catch (error: any) {
    if (!sigueVigente()) return;
    const detail = error.response?.data?.detail as
      DuplicadosErrorDetail | undefined;
    if (
      error.response?.status === 409 &&
      detail &&
      ["duplicado_logico_lote", "duplicado_operacion_en_curso"].includes(
        detail.categoria_error || "",
      ) &&
      esControlDuplicadosV2(detail.control_duplicados)
    ) {
      const controlAnterior = controlDuplicadosDialogo.value;
      const cambioMaterial = Boolean(
        controlAnterior &&
        (controlAnterior.datos_hash !== detail.control_duplicados.datos_hash ||
          controlAnterior.seleccion_hash !==
            detail.control_duplicados.seleccion_hash),
      );
      if (cambioMaterial) {
        resetearIdempotencyKeyProcesar();
        resetearIdempotencyKeyReintentar();
      } else {
        confirmacionDuplicadoProcesar.value = null;
        confirmacionDuplicadoReintentar.value = null;
      }
      aceptacionDuplicadoPendiente.value = null;
      actualizarControlDuplicadosActual(detail.control_duplicados);
      return;
    }
    showError(
      "No se pudieron cargar las coincidencias",
      detalleErrorComoTexto(
        error.response?.data?.detail,
        "Volvé a revisar el lote e intentá consultar nuevamente.",
      ),
    );
  } finally {
    if (requestId === detalleCoincidenciasRequestId) {
      loadingDetalleCoincidencias.value = false;
    }
  }
};

const detalleErrorComoTexto = (detail: unknown, fallback: string): string => {
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (!detail || typeof detail !== "object") {
    return fallback;
  }

  const data = detail as { mensaje?: unknown; errores?: unknown };
  const partes: string[] = [];
  if (typeof data.mensaje === "string" && data.mensaje.trim()) {
    partes.push(data.mensaje.trim());
  }
  if (Array.isArray(data.errores)) {
    partes.push(
      ...data.errores
        .filter((item): item is string => typeof item === "string")
        .map((item) => item.trim())
        .filter(Boolean),
    );
  }
  return partes.join(" ") || fallback;
};

const notificarResultado = (
  lote: LoteComprobante,
  mensaje: string,
  reintento = false,
) => {
  if (esEstadoLoteActivo(lote.estado)) {
    showInfo(reintento ? "Reintento iniciado" : "Emisión iniciada", mensaje);
  } else if (lote.estado === "fallido") {
    showError("No se emitió ningún comprobante", mensaje);
  } else if (lote.estado === "completado") {
    showSuccess("Emisión completa", mensaje);
  } else {
    showWarning(
      lote.estado === "requiere_reconciliacion"
        ? "Emisión sin confirmar"
        : "Lote con pendientes",
      mensaje,
    );
  }
};

const procesarLote = async () => {
  if (procesandoLote.value) return;
  if (!loteActual.value) {
    showWarning(
      "Selecciona un lote",
      "Primero valida un archivo o abre un lote ya cargado.",
    );
    return;
  }

  if (loteActual.value.bloqueo_emision) return;
  const contexto = crearContextoSolicitudDuplicados("procesar");
  if (!contexto) return;
  if (mostrarConfirmacionFechaFiscal.value) {
    confirmacionFiscalProcesarVigente.value = true;
  }
  procesandoLote.value = true;
  mostrarConfirmacionFechaFiscal.value = false;
  inicioProcesamientoLocal.value = new Date();
  timerNow.value = new Date();
  try {
    const resultado = await lotesComprobantesService.procesar(
      loteActual.value.id,
      confirmacionFechaFiscalLote.value,
      obtenerIdempotencyKeyProcesar(),
      confirmacionDuplicadoProcesar.value || undefined,
    );
    if (!contextoSolicitudDuplicadosVigente(contexto)) return;
    // El resultado recibido sigue visible aunque falle la recarga del resumen.
    loteActual.value = { ...loteActual.value, ...resultado.lote };
    notificarResultado(resultado.lote, resultado.mensaje);
    await cargarLotes(true);
    if (!contextoSolicitudDuplicadosVigente(contexto)) return;
    await cargarDetalleLote(resultado.lote.id, true);
    if (!resultado.en_progreso) {
      inicioProcesamientoLocal.value = null;
    }
  } catch (error: any) {
    inicioProcesamientoLocal.value = null;
    if (prepararConfirmacionDuplicadoLogico(error, contexto)) {
      return;
    }
    if (!contextoSolicitudDuplicadosVigente(contexto)) return;
    showError(
      "No se pudo emitir el lote",
      detalleErrorComoTexto(
        error.response?.data?.detail,
        "Revisa las observaciones y vuelve a intentarlo.",
      ),
    );
  } finally {
    procesandoLote.value = false;
  }
};

const solicitarConfirmacionEmisionLote = (event?: Event) => {
  if (!puedeProcesar.value) return;
  registrarOrigenFocoDialogoDuplicados(event);
  if (confirmacionFiscalProcesarVigente.value && idempotencyKeyProcesar.value) {
    void procesarLote();
    return;
  }
  mostrarConfirmacionFechaFiscal.value = true;
};

const refrescarLoteDespuesAccion = async (loteId: number) => {
  await cargarLotes(true);
  await cargarDetalleLote(loteId, true);
};

const solicitarConfirmacionReintentoFallidos = (event?: Event) => {
  if (!hayFallidosParaReintentar.value) {
    showWarning(
      "Sin fallidos para reintentar",
      "El lote no tiene comprobantes fallidos pendientes.",
    );
    return;
  }
  registrarOrigenFocoDialogoDuplicados(event);
  if (
    confirmacionFiscalReintentarVigente.value &&
    idempotencyKeyReintentar.value
  ) {
    void reintentarFallidos();
    return;
  }
  mostrarConfirmacionReintentoFallidos.value = true;
};

const confirmarRemanente = async (plan: PlanRemanente, evento: Event) => {
  const empresaId = empresaActivaId.value;
  if (!empresaId || resolviendoLote.value !== null) return;
  registrarOrigenFocoDialogoDuplicados(evento);
  if (
    !intentoRemanente || intentoRemanente.empresaId !== empresaId ||
    intentoRemanente.plan.lote_id !== plan.lote_id ||
    intentoRemanente.plan.operacion_id !== plan.operacion_id ||
    intentoRemanente.plan.confirmacion_fecha_fiscal !== plan.confirmacion_fecha_fiscal
  ) {
    intentoRemanente = { plan, empresaId, clave: crearIdempotencyKey() };
  }
  await reintentarFallidos(intentoRemanente);
};

const reintentarFallidos = async (intento?: IntentoRemanente, aceptacion?: string) => {
  if (resolviendoLote.value !== null || !loteActual.value) return;
  const loteId = loteActual.value.id;
  if (intento && (
    intento.empresaId !== empresaActivaId.value ||
    intento.plan.lote_id !== loteId || intento.plan.operacion_id !== origenRemanente.value ||
    loteActual.value.verificacion || intento.plan.bloqueo || !intento.plan.confirmacion_fecha_fiscal ||
    !intento.plan.comprobantes.length || !revisandoRemanente.value
  )) return;
  const contexto = crearContextoSolicitudDuplicados(intento ? "remanente" : "reintentar");
  if (!contexto) return;
  if (!intento && mostrarConfirmacionReintentoFallidos.value) {
    confirmacionFiscalReintentarVigente.value = true;
  }
  mostrarConfirmacionReintentoFallidos.value = false;
  resolviendoLote.value = "reintentar";

  try {
    const resultado = intento
      ? await lotesComprobantesService.reintentarFallidos(
          loteId,
          intento.plan.comprobantes.map(c => c.grupo_id),
          intento.plan.confirmacion_fecha_fiscal!,
          intento.clave,
          aceptacion,
          intento.plan.operacion_id,
        )
      : await lotesComprobantesService.reintentarFallidos(
          loteId,
          [],
          confirmacionReintentoFallidos.value,
          obtenerIdempotencyKeyReintentar(),
          confirmacionDuplicadoReintentar.value || undefined,
        );
    if (!contextoSolicitudDuplicadosVigente(contexto)) return;
    inicioProcesamientoLocal.value = new Date();
    notificarResultado(resultado.lote, resultado.mensaje, true);
    await refrescarLoteDespuesAccion(loteId);
    resetearIdempotencyKeyReintentar();
  } catch (error: any) {
    if (prepararConfirmacionDuplicadoLogico(error, contexto)) {
      return;
    }
    if (!contextoSolicitudDuplicadosVigente(contexto)) return;
    if (intento && [403, 409, 422].includes(error.response?.status)) {
      revisionRemanente.value?.invalidar(detalleErrorComoTexto(
        error.response.data?.detail,
        "La selección ya no está disponible.",
      ));
      return;
    }
    showError(
      intento ? "No se pudo confirmar el envío de la selección" : "No se pudieron reintentar los fallidos",
      detalleErrorComoTexto(
        error.response?.data?.detail,
        "No se pudo confirmar el inicio del reintento. Actualizá el estado del lote antes de volver a enviarlo.",
      ),
    );
  } finally {
    resolviendoLote.value = null;
  }
};

const confirmarDuplicadoLogicoLote = async () => {
  const accion = confirmacionDuplicadoPendiente.value;
  const token = aceptacionDuplicadoPendiente.value;
  if (!accion || !token) return;
  resetearConfirmacionDuplicadoPendiente();

  if (accion === "procesar") {
    confirmacionDuplicadoProcesar.value = token;
    await procesarLote();
  } else if (accion === "remanente") {
    if (intentoRemanente) await reintentarFallidos(intentoRemanente, token);
  } else if (accion === "reintentar") {
    confirmacionDuplicadoReintentar.value = token;
    await reintentarFallidos();
  }
};

const descartarGruposVisibles = async () => {
  if (!loteActual.value) return;
  const grupoIds = gruposDescartablesVisiblesIds.value;
  if (grupoIds.length === 0) {
    showWarning(
      "Sin comprobantes descartables",
      "La página actual no tiene comprobantes pendientes que puedan descartarse.",
    );
    return;
  }
  if (motivoDescartar.value.trim().length < 3) {
    showWarning(
      "Motivo requerido",
      "Indica por qué esos comprobantes no se van a emitir desde FactuFlow.",
    );
    return;
  }

  const loteId = loteActual.value.id;
  resolviendoLote.value = "descartar";
  try {
    const resultado = await lotesComprobantesService.descartarGrupos(
      loteId,
      grupoIds,
      motivoDescartar.value.trim(),
    );
    motivoDescartar.value = "";
    showSuccess("Comprobantes descartados", resultado.mensaje);
    await refrescarLoteDespuesAccion(loteId);
  } catch (error: any) {
    showError(
      "No se pudieron descartar",
      error.response?.data?.detail ||
        "Revisa que los comprobantes sigan pendientes y no emitidos.",
    );
  } finally {
    resolviendoLote.value = null;
  }
};

const actualizarTrasReanudacion = async (estado: VerificacionLote) => {
  const lote = loteActual.value;
  if (!lote?.verificacion || lote.verificacion.operacion_id !== estado.operacion_id) return;
  siguienteVerificacion.value = estado.siguiente;
  lote.verificacion = estado;
  showInfo(
    "Resultado del lote",
    resumenVerificacion(estado),
  );
  if (await cargarDetalleLote(lote.id, true)) await cargarLotes(true);
};

// Mientras el servidor verifica, la pantalla solo lee el avance.
watch(
  () => {
    const lote = loteActual.value;
    return lote?.verificacion?.en_curso
      ? `${empresaActivaId.value}-${lote.id}-${lote.verificacion.operacion_id}`
      : null;
  },
  (clave, _, limpiar) => {
    if (!clave || !loteActual.value) return;
    const id = loteActual.value.id;
    let vigente = true;
    let temporizador: number;
    let conError = false;
    limpiar(() => {
      vigente = false;
      window.clearTimeout(temporizador);
    });
    const consultar = async () => {
      const solicitud = detalleLoteRequestId;
      try {
        const resumen = await lotesComprobantesService.obtenerResumen(id);
        if (!vigente || solicitud !== detalleLoteRequestId || !loteActual.value) return;
        conError = false;
        if (resumen.verificacion?.en_curso) {
          loteActual.value.verificacion = resumen.verificacion;
        } else {
          if (await cargarDetalleLote(id, true)) await cargarLotes(true);
        }
      } catch (error) {
        if (vigente && !conError) {
          showError("No se pudo consultar el avance", mensajeErrorSeguimientoLote(error));
        }
        conError = true;
      } finally {
        if (vigente) {
          temporizador = window.setTimeout(
            consultar,
            conError ? POLLING_SEGUIMIENTO_BACKOFF_MAX_MS : 5000,
          );
        }
      }
    };
    temporizador = window.setTimeout(consultar, 5000);
  },
);

const verificarEstadoLote = async () => {
  const lote = loteActual.value;
  const empresa = empresaActivaId.value;
  if (!lote?.verificacion || lote.verificacion.en_curso || verificando.value) return;
  const solicitud = detalleLoteRequestId;
  const operacion = lote.verificacion.operacion_id;
  const vigente = () =>
    !componenteDesmontado &&
    empresaActivaId.value === empresa &&
    loteActual.value?.id === lote.id &&
    loteActual.value?.verificacion?.operacion_id === operacion;
  verificando.value = true;
  try {
    const avance = await lotesComprobantesService.verificarEstado(
      lote.id,
      operacion,
      siguienteVerificacion.value ?? 0,
    );
    if (!vigente() || solicitud !== detalleLoteRequestId) return;
    siguienteVerificacion.value = avance.siguiente;
    if (avance.en_curso) {
      lote.verificacion = avance;
      return;
    }
    await cargarDetalleLote(lote.id, true);
    if (
      !componenteDesmontado &&
      empresaActivaId.value === empresa &&
      loteActual.value?.id === lote.id
    ) {
      showInfo(
        "Verificación del lote",
        resumenVerificacion(avance),
      );
    }
  } catch (error: any) {
    if (vigente())
      showError("No se pudo verificar el lote", mensajeErrorDetalleLote(error));
  } finally {
    verificando.value = false;
  }
};

const reconciliarExterno = async () => {
  if (!loteActual.value || !grupoExternoSeleccionado.value) return;
  const grupo = grupoExternoSeleccionado.value;
  if (
    !grupo.tipo_comprobante ||
    !grupo.punto_venta_numero ||
    !grupo.fecha_emision
  ) {
    showWarning(
      "Datos incompletos",
      "El comprobante seleccionado no tiene tipo, punto de venta o fecha fiscal para reconciliar.",
    );
    return;
  }

  const numero = Number(externoNumero.value || 0);
  if (numero <= 0 || externoMotivo.value.trim().length < 3) {
    showWarning(
      "Datos requeridos",
      "Indica el número autorizado en ARCA y un motivo operativo.",
    );
    return;
  }

  const loteId = loteActual.value.id;
  const comprobante: ReconciliacionExternaItem = {
    grupo_id: grupo.id,
    tipo_comprobante: grupo.tipo_comprobante,
    punto_venta_numero: grupo.punto_venta_numero,
    numero,
    fecha_emision: grupo.fecha_emision,
    total: grupo.total_estimado ?? "0",
    cae: externoCae.value.trim() || undefined,
    motivo: externoMotivo.value.trim(),
  };

  resolviendoLote.value = "reconciliar";
  try {
    const resultado = await lotesComprobantesService.reconciliarExternos(
      loteId,
      [comprobante],
    );
    externoGrupoId.value = "";
    externoNumero.value = "";
    externoCae.value = "";
    externoMotivo.value = "";
    showSuccess("Comprobante reconciliado", resultado.mensaje);
    await refrescarLoteDespuesAccion(loteId);
  } catch (error: any) {
    showError(
      "No se pudo reconciliar",
      error.response?.data?.detail ||
        "FactuFlow no pudo verificar ese comprobante contra ARCA.",
    );
  } finally {
    resolviendoLote.value = null;
  }
};

const compactarLote = async () => {
  if (!loteActual.value) return;
  const loteId = loteActual.value.id;
  mostrarConfirmacionCompactar.value = false;
  resolviendoLote.value = "compactar";
  try {
    const resultado = await lotesComprobantesService.compactar(loteId);
    showSuccess("Lote compactado", resultado.mensaje);
    await refrescarLoteDespuesAccion(loteId);
  } catch (error: any) {
    showError(
      "No se pudo compactar",
      error.response?.data?.detail ||
        "Solo se pueden compactar lotes cerrados.",
    );
  } finally {
    resolviendoLote.value = null;
  }
};

const eliminarLote = async () => {
  if (!loteActual.value) return;
  if (motivoEliminar.value.trim().length < 3) {
    showWarning(
      "Motivo requerido",
      "Indica por qué quieres eliminar este lote sin emisión.",
    );
    return;
  }

  const loteId = loteActual.value.id;
  resolviendoLote.value = "eliminar";
  try {
    await lotesComprobantesService.eliminar(
      loteId,
      motivoEliminar.value.trim(),
    );
    motivoEliminar.value = "";
    loteActual.value = null;
    gruposLote.value = [];
    gruposLotePage.value = 1;
    gruposLoteTotal.value = 0;
    gruposLoteTotalPages.value = 0;
    showSuccess(
      "Lote eliminado",
      "Se eliminó el lote porque no tenía comprobantes emitidos ni inciertos.",
    );
    await cargarLotes(true);
    if (lotes.value[0]) {
      await cargarDetalleLote(lotes.value[0].id, true);
    }
  } catch (error: any) {
    showError(
      "No se pudo eliminar",
      error.response?.data?.detail ||
        "No se eliminan lotes con emisión o incertidumbre fiscal.",
    );
  } finally {
    resolviendoLote.value = null;
  }
};

const descargarObservado = async () => {
  if (!loteActual.value) {
    showWarning(
      "Selecciona un lote",
      "Abre un lote para descargar el archivo observado con el detalle por fila.",
    );
    return;
  }
  if (loteActual.value.compactado_at) {
    showWarning(
      "Lote compactado",
      "El detalle de filas ya fue eliminado para ahorrar espacio. El resumen del lote sigue disponible.",
    );
    return;
  }

  descargandoObservado.value = true;
  try {
    const archivo = await lotesComprobantesService.descargarArchivoObservado(
      loteActual.value.id,
    );
    downloadBlob(
      archivo,
      `${loteActual.value.nombre_archivo.replace(".xlsx", "")}-observado.xlsx`,
    );
  } catch (error: any) {
    showError(
      "No se pudo descargar el archivo observado",
      error.response?.data?.detail || "Vuelve a intentarlo.",
    );
  } finally {
    descargandoObservado.value = false;
  }
};

const contextoPollingVigente = (
  generation: number,
  empresaId: number,
): boolean =>
  !componenteDesmontado &&
  pollingGeneration === generation &&
  empresaActivaId.value === empresaId;

const prepararContextoPolling = (loteId: number) => {
  if (pollingLoteId === loteId) return;
  pollingLoteId = loteId;
  pollingInicioMs = Date.now();
  pollingErroresTemporales = 0;
};

const intervaloBasePolling = (): number => {
  const transcurridoMs = Math.max(
    Date.now() - (pollingInicioMs ?? Date.now()),
    0,
  );
  if (transcurridoMs < POLLING_SEGUIMIENTO_UMBRAL_INTERMEDIO_MS) {
    return POLLING_SEGUIMIENTO_INICIAL_MS;
  }
  if (transcurridoMs < POLLING_SEGUIMIENTO_UMBRAL_LARGO_MS) {
    return POLLING_SEGUIMIENTO_INTERMEDIO_MS;
  }
  return POLLING_SEGUIMIENTO_LARGO_MS;
};

const intervaloSiguientePolling = (): number => {
  const base = intervaloBasePolling();
  if (pollingErroresTemporales === 0) return base;
  return Math.min(
    base * 2 ** pollingErroresTemporales,
    POLLING_SEGUIMIENTO_BACKOFF_MAX_MS,
  );
};

const aplicarSeguimientoLote = (seguimiento: LoteComprobanteSeguimiento) => {
  const index = lotes.value.findIndex((lote) => lote.id === seguimiento.id);
  if (index >= 0) {
    lotes.value[index] = { ...lotes.value[index], ...seguimiento };
  }
  if (loteActual.value?.id === seguimiento.id) {
    loteActual.value = { ...loteActual.value, ...seguimiento };
  }
};

const detenerPolling = (invalidar = false) => {
  if (invalidar) pollingGeneration += 1;
  if (pollingHandle.value !== null) {
    window.clearTimeout(pollingHandle.value);
    pollingHandle.value = null;
  }
  pollingInicioMs = null;
  pollingLoteId = null;
  pollingErroresTemporales = 0;
  inicioProcesamientoLocal.value = null;
};

const programarSiguientePolling = (generation: number, empresaId: number) => {
  if (!contextoPollingVigente(generation, empresaId)) return;
  const lote = seleccionarLoteParaSeguimiento();
  if (!lote) {
    detenerPolling();
    return;
  }
  prepararContextoPolling(lote.id);
  pollingHandle.value = window.setTimeout(() => {
    pollingHandle.value = null;
    void ejecutarCicloPolling(generation, empresaId);
  }, intervaloSiguientePolling());
};

const ejecutarCicloPolling = async (generation: number, empresaId: number) => {
  if (
    !contextoPollingVigente(generation, empresaId) ||
    pollingSeguimientoEnCurso.value
  ) {
    return;
  }
  const lote = seleccionarLoteParaSeguimiento();
  if (!lote) {
    detenerPolling();
    return;
  }
  prepararContextoPolling(lote.id);
  pollingSeguimientoEnCurso.value = true;
  try {
    const seguimiento = await lotesComprobantesService.obtenerSeguimiento(
      lote.id,
    );
    if (!contextoPollingVigente(generation, empresaId)) return;
    pollingErroresTemporales = 0;
    aplicarSeguimientoLote(seguimiento);
    if (!esEstadoLoteActivo(seguimiento.estado)) {
      await cargarLotes(true);
      if (!contextoPollingVigente(generation, empresaId)) return;
      if (loteActual.value?.id === seguimiento.id) {
        await cargarDetalleLote(seguimiento.id, true);
      }
    }
  } catch (error: any) {
    if (!contextoPollingVigente(generation, empresaId)) return;
    pollingErroresTemporales = esErrorSeguimientoTemporal(error)
      ? pollingErroresTemporales + 1
      : 0;
    showError(
      "No se pudo actualizar el seguimiento del lote",
      mensajeErrorSeguimientoLote(error),
    );
  } finally {
    pollingSeguimientoEnCurso.value = false;
    if (!contextoPollingVigente(generation, empresaId)) {
      if (!componenteDesmontado && hayProcesamientoEnCurso.value) {
        iniciarPolling();
      }
    } else if (seleccionarLoteParaSeguimiento()) {
      programarSiguientePolling(generation, empresaId);
    } else {
      detenerPolling();
    }
  }
};

const iniciarPolling = () => {
  if (
    pollingHandle.value !== null ||
    pollingSeguimientoEnCurso.value ||
    componenteDesmontado
  ) {
    return;
  }
  const empresaId = empresaActivaId.value;
  const lote = seleccionarLoteParaSeguimiento();
  if (!empresaId || !lote) return;
  if (!inicioProcesamientoLocal.value) {
    inicioProcesamientoLocal.value = new Date();
  }
  pollingInicioMs = Date.now();
  pollingLoteId = lote.id;
  pollingErroresTemporales = 0;
  const generation = ++pollingGeneration;
  programarSiguientePolling(generation, empresaId);
};
const iniciarTimer = () => {
  if (timerHandle.value !== null) return;
  timerNow.value = new Date();
  timerHandle.value = window.setInterval(() => {
    timerNow.value = new Date();
  }, 1000);
};

const detenerTimer = () => {
  if (timerHandle.value === null) return;

  window.clearInterval(timerHandle.value);
  timerHandle.value = null;
};

watch(hayProcesamientoEnCurso, (activo) => {
  if (activo) {
    iniciarPolling();
    iniciarTimer();
  } else {
    detenerPolling();
    detenerTimer();
  }
});

watch([archivoSeleccionado, empresaActivaId], ([archivo, empresaId]) => {
  if (!archivo || !empresaId || deteccionFormato.value) {
    return;
  }
  detectarFormatoArchivo(archivo);
});

watch(
  [
    formatoSeleccionadoId,
    puntoVentaModo,
    puntoVentaNumero,
    conceptoModo,
    descripcionItemModo,
    descripcionItemFija,
    fechaEmisionModo,
    fechaEmisionFija,
    fechaServicioDesdeModo,
    fechaServicioDesdeFija,
    fechaServicioHastaModo,
    fechaServicioHastaFija,
    fechaVtoPagoModo,
    fechaVtoPagoFija,
  ],
  () => {
    if (aplicandoPerfil.value || !perfilAplicadoId.value) return;
    configuracionModificada.value = true;
    perfilAplicadoId.value = null;
    formatoAplicadoPorPerfilId.value = null;
  },
);

watch(
  empresaActivaId,
  async (empresaId) => {
    const sigueVigente = () =>
      !componenteDesmontado && empresaActivaId.value === empresaId;
    detenerPolling(true);
    validacionRequestId += 1;
    validandoArchivo.value = false;
    operacionDuplicadosRequestId += 1;
    detalleLoteRequestId += 1;
    gruposLoteRequestId += 1;
    formatosImportacionRequestId += 1;
    perfilesCargaMasivaRequestId += 1;
    puntosVentaRequestId += 1;
    loadingLotes.value = false;
    loadingGruposLote.value = false;
    loadingPerfiles.value = false;
    archivoSeleccionado.value = null;
    loteActual.value = null;
    lotes.value = [];
    gruposLote.value = [];
    gruposLotePage.value = 1;
    gruposLoteTotal.value = 0;
    gruposLoteTotalPages.value = 0;
    grupoEstadoFiltro.value = "";
    resetearIdempotencyKeyProcesar();
    resetearIdempotencyKeyReintentar();
    resetearConfirmacionDuplicadoPendiente();
    deteccionFormato.value = null;
    formatosImportacion.value = [];
    perfilesCargaMasiva.value = [];
    puntosVenta.value = [];
    perfilSeleccionadoId.value = "";
    perfilAplicadoId.value = null;
    configuracionModificada.value = false;
    limpiarConfiguracionLote();

    if (!empresaId) return;
    await cargarFormatosImportacion();
    if (!sigueVigente()) return;
    await cargarPuntosVenta();
    if (!sigueVigente()) return;
    await cargarPerfilesCargaMasiva();
    if (!sigueVigente()) return;
    await cargarLotes();
  },
  { immediate: false },
);

onMounted(async () => {
  componenteDesmontado = false;
  if (!empresaActivaId.value) {
    await empresaStore.inicializarEmpresaActiva();
  }

  await cargarLotes();
  await cargarFormatosImportacion();
  await cargarPuntosVenta();
  await cargarPerfilesCargaMasiva();
  if (lotes.value[0]) {
    await cargarDetalleLote(lotes.value[0].id);
  }
});

onBeforeUnmount(() => {
  componenteDesmontado = true;
  detalleLoteRequestId += 1;
  gruposLoteRequestId += 1;
  formatosImportacionRequestId += 1;
  perfilesCargaMasivaRequestId += 1;
  puntosVentaRequestId += 1;
  detenerPolling(true);
  detenerTimer();
});
</script>

<template>
  <div class="space-y-6">
    <div
      class="flex flex-col gap-4 xl:flex-row xl:items-end xl:justify-between"
    >
      <div>
        <h1 class="text-3xl font-bold text-gray-900">
          Emisión masiva
        </h1>
        <p class="mt-2 max-w-3xl text-gray-600">
          Carga un Excel, revisa errores antes de emitir y sigue el resultado
          del lote sin perder contexto técnico.
        </p>
      </div>

      <div
        class="rounded-xl border border-gray-200 bg-white px-4 py-3 text-sm text-gray-600 shadow-sm"
      >
        <p class="font-semibold text-gray-900">
          Emisor activo
        </p>
        <p>
          {{
            empresaActiva?.razon_social ||
              "Selecciona una empresa para empezar."
          }}
        </p>
      </div>
    </div>

    <BaseAlert
      v-if="!empresaActivaId"
      type="warning"
    >
      Selecciona un emisor activo antes de descargar la plantilla o subir el
      archivo.
    </BaseAlert>

    <BaseCard>
      <div class="grid gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
        <div>
          <div class="flex items-center gap-2">
            <Cog6ToothIcon class="h-5 w-5 text-primary-600" />
            <h2 class="text-lg font-semibold text-gray-900">
              Perfil de carga masiva
            </h2>
          </div>
          <p class="mt-2 text-sm text-gray-600">
            Usa una configuración habitual del emisor activo. Todo lo aplicado
            queda visible y editable antes de validar.
          </p>
          <div class="mt-4 grid gap-3 md:grid-cols-[1fr_auto] md:items-end">
            <BaseSelect
              v-model="perfilSeleccionadoId"
              label="Perfil de carga masiva"
              :options="perfilesOptions"
              placeholder="Sin perfil de carga masiva"
              :disabled="loadingPerfiles || perfilesCargaMasiva.length === 0"
              @update:model-value="handlePerfilSeleccionado"
            />
            <router-link
              to="/empresa"
              class="inline-flex min-h-[42px] items-center justify-center rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 transition-colors hover:bg-gray-50"
            >
              Administrar perfiles de carga masiva
            </router-link>
          </div>
        </div>

        <div
          class="rounded-lg border border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-700"
        >
          <p class="font-medium text-gray-900">
            {{
              perfilAplicado
                ? `Perfil de carga masiva aplicado: ${perfilAplicado.nombre}`
                : "Sin perfil de carga masiva aplicado"
            }}
          </p>
          <p
            v-if="configuracionModificada"
            class="mt-1 text-amber-700"
          >
            Configuración modificada en esta carga. Se validará sin snapshot de
            perfil de carga masiva.
          </p>
          <p
            v-else
            class="mt-1 text-gray-500"
          >
            {{
              perfilesCargaMasiva.length
                ? "Puedes cambiarlo antes de validar."
                : "Configuralos desde Emisores."
            }}
          </p>
        </div>
      </div>
    </BaseCard>

    <BaseCard>
      <div
        class="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between"
      >
        <div>
          <p class="text-sm font-semibold uppercase text-brand-teal">
            Guía rápida
          </p>
          <h2 class="mt-1 text-lg font-semibold text-brand-ink">
            Cargar, validar y recién después emitir
          </h2>
          <p class="mt-2 max-w-3xl text-sm text-brand-slate">
            La ayuda queda disponible para primeras cargas sin ocupar el flujo
            habitual. Las decisiones fiscales se completan más abajo antes de
            validar.
          </p>
        </div>

        <div class="flex flex-wrap gap-3">
          <BaseButton
            variant="secondary"
            :loading="descargandoPlantilla"
            :disabled="!empresaActivaId"
            @click="descargarPlantilla"
          >
            <ArrowDownTrayIcon class="mr-2 h-5 w-5" />
            Descargar plantilla
          </BaseButton>
          <BaseButton
            variant="ghost"
            @click="guiaCargaMasivaExpandida = !guiaCargaMasivaExpandida"
          >
            {{ guiaCargaMasivaExpandida ? "Ocultar guía" : "Ver guía" }}
          </BaseButton>
        </div>
      </div>

      <div
        v-if="guiaCargaMasivaExpandida"
        class="mt-5 grid gap-3 lg:grid-cols-3"
      >
        <div class="rounded-lg border border-border-subtle bg-surface-page p-4">
          <p class="text-sm font-semibold text-brand-ink">
            1. Prepará el archivo
          </p>
          <p class="mt-2 text-sm text-brand-slate">
            Usá la plantilla oficial o una plantilla del perfil de carga masiva.
            Una fila representa un ítem.
          </p>
        </div>

        <div class="rounded-lg border border-border-subtle bg-surface-page p-4">
          <p class="text-sm font-semibold text-brand-ink">
            2. Confirmá configuración fiscal
          </p>
          <p class="mt-2 text-sm text-brand-slate">
            Punto de venta, concepto ARCA, descripción y fechas quedan visibles
            antes de validar. No hay defaults fiscales ocultos.
          </p>
        </div>

        <div class="rounded-lg border border-border-subtle bg-surface-page p-4">
          <p class="text-sm font-semibold text-brand-ink">
            3. Revisá antes de emitir
          </p>
          <p class="mt-2 text-sm text-brand-slate">
            La validación solo prepara el lote. La emisión sigue separada y
            exige confirmación fiscal irreversible.
          </p>
        </div>
      </div>
    </BaseCard>
    <BaseCard>
      <div class="grid gap-6 xl:grid-cols-[1.2fr_0.8fr]">
        <div>
          <div class="flex items-center gap-2">
            <CloudArrowUpIcon class="h-5 w-5 text-primary-600" />
            <h2 class="text-lg font-semibold text-gray-900">
              Validar archivo
            </h2>
          </div>
          <p class="mt-2 text-sm text-gray-600">
            Sube la plantilla oficial o un archivo `.xlsx` externo y confirma la
            plantilla/formato antes de validar.
          </p>

          <div
            class="mt-4 rounded-2xl border-2 border-dashed border-gray-300 bg-gray-50 p-6"
          >
            <input
              ref="fileInputRef"
              type="file"
              accept=".xlsx"
              class="hidden"
              @change="handleArchivoSeleccionado"
            >

            <div
              class="flex flex-col gap-3 md:flex-row md:items-center md:justify-between"
            >
              <div>
                <p class="font-medium text-gray-900">
                  {{
                    archivoSeleccionado?.name ||
                      "Todavía no seleccionaste ningún archivo."
                  }}
                </p>
                <p class="mt-1 text-sm text-gray-500">
                  {{
                    archivoSeleccionado
                      ? "Cuando confirmes, el sistema validara fila por fila antes de emitir."
                      : "Sube el Excel y revisa el resumen antes de emitir."
                  }}
                </p>
              </div>

              <div class="flex flex-wrap gap-3">
                <BaseButton
                  variant="secondary"
                  @click="triggerFileSelection"
                >
                  <DocumentDuplicateIcon class="mr-2 h-5 w-5" />
                  Elegir archivo
                </BaseButton>
                <BaseButton
                  :loading="validandoArchivo"
                  :disabled="!puedeValidar"
                  @click="validarArchivo"
                >
                  <CheckCircleIcon class="mr-2 h-5 w-5" />
                  Validar lote
                </BaseButton>
              </div>
            </div>
          </div>

          <div
            v-if="archivoSeleccionado"
            class="mt-4 rounded-xl border border-gray-200 bg-white p-4"
          >
            <div
              class="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between"
            >
              <div>
                <p class="text-sm font-semibold text-gray-900">
                  Plantilla/formato de importación
                </p>
                <p class="mt-1 text-sm text-gray-600">
                  {{
                    detectandoFormato
                      ? "Detectando columnas del Excel..."
                      : candidatoPrincipal
                        ? `Sugerencia: ${candidatoPrincipal.nombre} (${Math.round(candidatoPrincipal.score * 100)}%)`
                        : "Selecciona la plantilla/formato que corresponde al origen del archivo."
                  }}
                </p>
              </div>
              <span
                v-if="candidatoSeleccionado"
                class="inline-flex rounded-full bg-sky-50 px-3 py-1 text-xs font-semibold text-sky-700"
              >
                Confianza {{ candidatoSeleccionado.confianza }}
              </span>
            </div>

            <div class="mt-4 grid gap-4 lg:grid-cols-[0.8fr_1.2fr]">
              <BaseSelect
                v-model="formatoSeleccionadoId"
                label="Plantilla/formato"
                :options="formatosOptions"
                placeholder="Selecciona una plantilla"
                :disabled="detectandoFormato"
              />

              <div class="rounded-lg bg-gray-50 p-3 text-sm text-gray-700">
                <p class="font-medium text-gray-900">
                  Columnas detectadas
                </p>
                <p class="mt-1 break-words">
                  {{
                    deteccionFormato?.headers_detectados.join(", ") ||
                      "Todavía no se analizaron encabezados."
                  }}
                </p>
              </div>
            </div>

            <BaseAlert
              v-if="requiereElegirFormato"
              type="warning"
              class="mt-4"
            >
              <div
                class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
              >
                <span>
                  {{
                    hayConflictoFormatoPerfil
                      ? "El perfil de carga masiva trae una plantilla, pero el Excel coincide con otra de alta confianza. Confirma cuál corresponde antes de validar."
                      : deteccionFormato
                        ? "Confirma una plantilla/formato antes de validar. Si el mapeo no coincide, el sistema puede interpretar mal importes, receptor o punto de venta."
                        : "Todavía no se analizaron los encabezados del Excel. El análisis debería iniciar automáticamente; si no avanza, reinténtalo."
                  }}
                </span>
                <div class="flex flex-wrap gap-2">
                  <BaseButton
                    v-if="hayConflictoFormatoPerfil"
                    size="sm"
                    variant="secondary"
                    @click="usarFormatoSugerido"
                  >
                    Usar sugerido
                  </BaseButton>
                  <BaseButton
                    v-if="hayConflictoFormatoPerfil"
                    size="sm"
                    variant="secondary"
                    @click="usarFormatoDelPerfil"
                  >
                    Usar perfil
                  </BaseButton>
                  <BaseButton
                    v-if="!deteccionFormato"
                    size="sm"
                    variant="secondary"
                    :loading="detectandoFormato"
                    @click="
                      archivoSeleccionado &&
                        detectarFormatoArchivo(archivoSeleccionado)
                    "
                  >
                    Analizar encabezados
                  </BaseButton>
                </div>
              </div>
            </BaseAlert>
          </div>

          <div
            v-if="archivoSeleccionado"
            class="mt-6 rounded-xl border border-border-subtle bg-surface-page p-4"
          >
            <p class="text-sm font-semibold uppercase text-brand-teal">
              Configuración fiscal del lote
            </p>
            <h3 class="mt-1 text-base font-semibold text-brand-ink">
              Requisitos antes de validar
            </h3>
            <p class="mt-2 text-sm text-brand-slate">
              Completá estos datos para que la validación use una configuración
              explícita y revisable.
            </p>
          </div>

          <div
            v-if="archivoSeleccionado"
            class="mt-4 rounded-xl border border-indigo-200 bg-indigo-50 p-4"
          >
            <div class="flex items-start gap-3">
              <InformationCircleIcon
                class="mt-0.5 h-5 w-5 flex-shrink-0 text-indigo-700"
              />
              <div>
                <p class="text-sm font-semibold text-indigo-950">
                  Punto de venta
                </p>
                <p class="mt-1 text-sm text-indigo-900">
                  Podés usar el punto de venta definido en el archivo o fijar
                  uno elegible para emitir en este emisor.
                </p>
              </div>
            </div>

            <div class="mt-4 grid gap-3 text-sm text-gray-800 lg:grid-cols-2">
              <label class="rounded-lg border border-indigo-100 bg-white p-3">
                <span class="flex items-center gap-2 font-medium">
                  <input
                    v-model="puntoVentaModo"
                    type="radio"
                    value="archivo"
                    class="h-4 w-4 text-primary-600"
                  >
                  Utilizar punto de venta definido en el archivo
                </span>
              </label>
              <label class="rounded-lg border border-indigo-100 bg-white p-3">
                <span class="flex items-center gap-2 font-medium">
                  <input
                    v-model="puntoVentaModo"
                    type="radio"
                    value="fijo"
                    class="h-4 w-4 text-primary-600"
                    :disabled="
                      puntosVentaFactuflow.length === 0 ||
                        puntosVentaStore.preparingForSelection
                    "
                  >
                  Utilizar punto de venta del emisor
                </span>
                <BaseSelect
                  v-model="puntoVentaNumero"
                  class="mt-3"
                  label="Punto de venta"
                  :options="puntoVentaOptions"
                  :disabled="
                    puntoVentaModo !== 'fijo' ||
                      puntosVentaFactuflow.length === 0 ||
                      puntosVentaStore.preparingForSelection
                  "
                />
              </label>
            </div>

            <BaseAlert
              v-if="puntosVentaStore.preparationError"
              type="warning"
              class="mt-4"
            >
              {{ puntosVentaStore.preparationError }}
            </BaseAlert>
            <BaseAlert
              v-else-if="
                !puntosVentaStore.preparingForSelection &&
                  puntosVentaFactuflow.length === 0
              "
              type="warning"
              class="mt-4"
            >
              Para elegir un punto fijo, comprobalo con ARCA y habilitalo desde
              Puntos de venta.
            </BaseAlert>
            <BaseAlert
              v-else-if="puntoVentaModo === 'fijo' && !puntoVentaNumero"
              type="warning"
              class="mt-4"
            >
              Seleccioná el punto de venta del emisor antes de validar.
            </BaseAlert>
          </div>

          <div
            v-if="archivoSeleccionado"
            class="mt-4 rounded-xl border border-sky-200 bg-sky-50 p-4"
          >
            <div class="flex items-start gap-3">
              <InformationCircleIcon
                class="mt-0.5 h-5 w-5 flex-shrink-0 text-sky-700"
              />
              <div>
                <p class="text-sm font-semibold text-sky-950">
                  Tipo de concepto fiscal ARCA obligatorio
                </p>
                <p class="mt-1 text-sm text-sky-900">
                  Definí si el lote corresponde a productos, servicios o si el
                  Excel lo indica fila por fila. No se usa un valor por defecto.
                </p>
              </div>
            </div>

            <div class="mt-4 grid gap-3 text-sm text-gray-800 md:grid-cols-3">
              <label class="rounded-lg border border-sky-100 bg-white p-3">
                <span class="flex items-center gap-2 font-medium">
                  <input
                    v-model="conceptoModo"
                    type="radio"
                    value="productos"
                    class="h-4 w-4 text-primary-600"
                  >
                  Productos
                </span>
              </label>
              <label class="rounded-lg border border-sky-100 bg-white p-3">
                <span class="flex items-center gap-2 font-medium">
                  <input
                    v-model="conceptoModo"
                    type="radio"
                    value="servicios"
                    class="h-4 w-4 text-primary-600"
                  >
                  Servicios
                </span>
              </label>
              <label class="rounded-lg border border-sky-100 bg-white p-3">
                <span class="flex items-center gap-2 font-medium">
                  <input
                    v-model="conceptoModo"
                    type="radio"
                    value="archivo"
                    class="h-4 w-4 text-primary-600"
                  >
                  Definido por el archivo
                </span>
                <span class="mt-2 block text-xs text-gray-600">
                  El Excel debe tener una columna con Producto o Servicio en
                  todas las filas.
                </span>
              </label>
            </div>

            <BaseAlert
              v-if="!conceptoModo"
              type="warning"
              class="mt-4"
            >
              Elegí el tipo de concepto fiscal ARCA antes de validar. Sin esta
              confirmación el lote no puede quedar listo para emitir.
            </BaseAlert>
          </div>

          <div
            v-if="archivoSeleccionado"
            class="mt-4 rounded-xl border border-violet-200 bg-violet-50 p-4"
          >
            <div class="flex items-start gap-3">
              <InformationCircleIcon
                class="mt-0.5 h-5 w-5 flex-shrink-0 text-violet-700"
              />
              <div>
                <p class="text-sm font-semibold text-violet-950">
                  Descripción facturada obligatoria
                </p>
                <p class="mt-1 text-sm text-violet-900">
                  Esto es el texto del ítem que verá el receptor, por ejemplo
                  Honorarios o Zapatillas. Es distinto del tipo fiscal ARCA.
                </p>
              </div>
            </div>

            <div class="mt-4 grid gap-3 text-sm text-gray-800 lg:grid-cols-2">
              <label class="rounded-lg border border-violet-100 bg-white p-3">
                <span class="flex items-center gap-2 font-medium">
                  <input
                    v-model="descripcionItemModo"
                    type="radio"
                    value="archivo"
                    class="h-4 w-4 text-primary-600"
                  >
                  Utilizar la descripción del archivo
                </span>
                <span class="mt-2 block text-xs text-gray-600">
                  El Excel debe traer una columna de descripción del ítem con
                  valor en todas las filas.
                </span>
              </label>
              <label class="rounded-lg border border-violet-100 bg-white p-3">
                <span class="flex flex-wrap items-center gap-2 font-medium">
                  <input
                    v-model="descripcionItemModo"
                    type="radio"
                    value="fija"
                    class="h-4 w-4 text-primary-600"
                  >
                  Utilizar esta descripción para todo el lote
                </span>
                <input
                  v-model="descripcionItemFija"
                  type="text"
                  :disabled="descripcionItemModo !== 'fija'"
                  placeholder="Ej.: Honorarios profesionales"
                  class="mt-3 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm disabled:bg-gray-100"
                >
              </label>
            </div>

            <BaseAlert
              v-if="!descripcionItemCompleta"
              type="warning"
              class="mt-4"
            >
              Definí la descripción facturada antes de validar. No se usará una
              descripción oculta del formato ni del sistema.
            </BaseAlert>
          </div>

          <div
            v-if="archivoSeleccionado"
            class="mt-4 rounded-xl border border-rose-200 bg-rose-50 p-4"
          >
            <div class="flex items-start gap-3">
              <ExclamationTriangleIcon
                class="mt-0.5 h-5 w-5 flex-shrink-0 text-rose-700"
              />
              <div>
                <p class="text-sm font-semibold text-rose-950">
                  Fechas fiscales obligatorias
                </p>
                <p class="mt-1 text-sm text-rose-900">
                  La fecha de emisión no se completa automáticamente con la
                  fecha de hoy. Elegí qué fecha se usará antes de validar.
                </p>
              </div>
            </div>

            <div class="mt-4 grid gap-4 xl:grid-cols-2">
              <div class="rounded-lg border border-rose-100 bg-white p-4">
                <p class="text-sm font-semibold text-gray-900">
                  Fecha de emisión
                </p>
                <div class="mt-3 space-y-3 text-sm text-gray-700">
                  <label class="flex items-center gap-2">
                    <input
                      v-model="fechaEmisionModo"
                      type="radio"
                      value="archivo"
                      class="h-4 w-4 text-primary-600"
                    >
                    Utilizar la fecha del archivo
                  </label>
                  <div class="flex flex-wrap items-center gap-2">
                    <label class="flex items-center gap-2">
                      <input
                        v-model="fechaEmisionModo"
                        type="radio"
                        value="fija"
                        class="h-4 w-4 text-primary-600"
                      >
                      Utilizar esta fecha para todos</label>
                    <FechaArgentina
                      v-model="fechaEmisionFija"
                      aria-label="Fecha de emisión fija"
                      :disabled="fechaEmisionModo !== 'fija'"
                      class="rounded-lg border border-gray-300 px-3 py-2 text-sm disabled:bg-gray-100"
                    />
                  </div>
                </div>
              </div>

              <div class="rounded-lg border border-rose-100 bg-white p-4">
                <p class="text-sm font-semibold text-gray-900">
                  Periodo y vencimiento de servicios
                </p>
                <div class="mt-3 space-y-4 text-sm text-gray-700">
                  <div>
                    <p class="font-medium text-gray-800">
                      Desde
                    </p>
                    <label class="mt-2 flex items-center gap-2">
                      <input
                        v-model="fechaServicioDesdeModo"
                        type="radio"
                        value="archivo"
                        class="h-4 w-4 text-primary-600"
                      >
                      Utilizar la fecha del archivo
                    </label>
                    <div class="mt-2 flex flex-wrap items-center gap-2">
                      <label class="flex items-center gap-2">
                        <input
                          v-model="fechaServicioDesdeModo"
                          type="radio"
                          value="fija"
                          class="h-4 w-4 text-primary-600"
                        >
                        Fijar</label>
                      <FechaArgentina
                        v-model="fechaServicioDesdeFija"
                        aria-label="Inicio del servicio fijo"
                        :disabled="fechaServicioDesdeModo !== 'fija'"
                        class="rounded-lg border border-gray-300 px-3 py-2 text-sm disabled:bg-gray-100"
                      />
                    </div>
                  </div>

                  <div>
                    <p class="font-medium text-gray-800">
                      Hasta
                    </p>
                    <label class="mt-2 flex items-center gap-2">
                      <input
                        v-model="fechaServicioHastaModo"
                        type="radio"
                        value="archivo"
                        class="h-4 w-4 text-primary-600"
                      >
                      Utilizar la fecha del archivo
                    </label>
                    <div class="mt-2 flex flex-wrap items-center gap-2">
                      <label class="flex items-center gap-2">
                        <input
                          v-model="fechaServicioHastaModo"
                          type="radio"
                          value="fija"
                          class="h-4 w-4 text-primary-600"
                        >
                        Fijar</label>
                      <FechaArgentina
                        v-model="fechaServicioHastaFija"
                        aria-label="Fin del servicio fijo"
                        :disabled="fechaServicioHastaModo !== 'fija'"
                        class="rounded-lg border border-gray-300 px-3 py-2 text-sm disabled:bg-gray-100"
                      />
                    </div>
                  </div>

                  <div>
                    <p class="font-medium text-gray-800">
                      Vencimiento de pago
                    </p>
                    <label class="mt-2 flex items-center gap-2">
                      <input
                        v-model="fechaVtoPagoModo"
                        type="radio"
                        value="archivo"
                        class="h-4 w-4 text-primary-600"
                      >
                      Utilizar la fecha del archivo
                    </label>
                    <div class="mt-2 flex flex-wrap items-center gap-2">
                      <label class="flex items-center gap-2">
                        <input
                          v-model="fechaVtoPagoModo"
                          type="radio"
                          value="fija"
                          class="h-4 w-4 text-primary-600"
                        >
                        Fijar</label>
                      <FechaArgentina
                        v-model="fechaVtoPagoFija"
                        aria-label="Vencimiento de pago fijo"
                        :disabled="fechaVtoPagoModo !== 'fija'"
                        class="rounded-lg border border-gray-300 px-3 py-2 text-sm disabled:bg-gray-100"
                      />
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <BaseAlert
              v-if="!opcionesFechasCompletas"
              type="warning"
              class="mt-4"
            >
              Completa la decisión de fechas antes de validar. Si una fecha del
              archivo queda fuera de la ventana ARCA, el lote quedara observado
              y deberas elegir una fecha permitida antes de emitir.
            </BaseAlert>
          </div>
          <div
            v-if="archivoSeleccionado"
            class="mt-4 rounded-xl border border-border-subtle bg-surface-page p-4"
          >
            <div
              class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
            >
              <div>
                <p class="text-sm font-semibold text-brand-ink">
                  {{ resumenRequisitosValidacion }}
                </p>
                <p class="mt-1 text-sm text-brand-slate">
                  El lote se valida con el mismo control existente; esta acción
                  solo queda al final de los datos requeridos.
                </p>
              </div>
              <BaseButton
                data-testid="validar-lote-final"
                :loading="validandoArchivo"
                :disabled="!puedeValidar"
                @click="validarArchivo"
              >
                <CheckCircleIcon class="mr-2 h-5 w-5" />
                Validar lote
              </BaseButton>
            </div>
          </div>
        </div>

        <div
          data-testid="validacion-requisitos"
          class="rounded-xl border border-border-subtle bg-surface-page p-4"
        >
          <div class="flex items-start gap-3">
            <ExclamationTriangleIcon
              class="mt-0.5 h-5 w-5 text-status-warning"
            />
            <div>
              <h3 class="font-semibold text-brand-ink">
                Checklist de validación
              </h3>
              <p class="mt-1 text-sm text-brand-slate">
                {{ requisitosCompletosValidacion }} de
                {{ totalRequisitosValidacion }} requisitos completos.
              </p>
            </div>
          </div>
          <ul class="mt-4 space-y-3 text-sm">
            <li
              v-for="requisito in requisitosValidacion"
              :key="requisito.label"
              class="flex gap-3 rounded-lg border border-border-subtle bg-surface-card p-3"
            >
              <CheckCircleIcon
                v-if="requisito.completo"
                class="mt-0.5 h-5 w-5 flex-shrink-0 text-status-success"
              />
              <ExclamationTriangleIcon
                v-else
                class="mt-0.5 h-5 w-5 flex-shrink-0 text-status-warning"
              />
              <span>
                <span class="block font-medium text-brand-ink">
                  {{ requisito.label }}
                </span>
                <span class="mt-1 block text-brand-slate">
                  {{ requisito.detalle }}
                </span>
              </span>
            </li>
          </ul>
        </div>
      </div>
    </BaseCard>

    <div class="grid gap-6 xl:grid-cols-[1.4fr_0.6fr]">
      <div class="space-y-6">
        <BaseCard v-if="loadingLotes && !loteActual">
          <div class="flex justify-center py-10">
            <BaseSpinner />
          </div>
        </BaseCard>

        <template v-else-if="loteActual">
          <BaseCard>
            <div
              class="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between"
            >
              <div>
                <div class="flex flex-wrap items-center gap-3">
                  <h2 class="min-w-0 break-words text-xl font-semibold text-gray-900">
                    {{ loteActual.nombre_archivo }}
                  </h2>
                  <span
                    :class="[
                      'inline-flex rounded-full px-3 py-1 text-xs font-semibold',
                      loteEstadoColor,
                    ]"
                  >
                    {{ loteEstadoNombre }}
                  </span>
                </div>
                <p
                  v-if="!resultadoVisible"
                  class="mt-2 text-sm text-brand-slate"
                >
                  {{
                    mensajeResumenLotePresentacion || "Sin novedades por ahora."
                  }}
                </p>
                <p
                  v-if="!resultadoVisible"
                  class="mt-2 text-sm font-medium text-brand-teal"
                >
                  Siguiente acción: {{ siguienteAccionLote }}
                </p>
                <p class="mt-2 text-xs text-brand-slate">
                  Cargado {{ formatDateTime(loteActual.created_at) }} | Inicio
                  {{ formatDateTime(loteActual.started_at) }} | Fin
                  {{ formatDateTime(loteActual.finished_at) }}
                </p>
              </div>

              <div class="flex flex-wrap gap-3">
                <BaseButton
                  variant="secondary"
                  :loading="descargandoObservado"
                  :disabled="!!loteActual.compactado_at"
                  @click="descargarObservado"
                >
                  <ArrowDownTrayIcon class="mr-2 h-5 w-5" />
                  Descargar observado
                </BaseButton>
                <BaseButton
                  v-if="loteActual.estado === 'validado'"
                  :loading="procesandoLote"
                  :disabled="!puedeProcesar"
                  @click="solicitarConfirmacionEmisionLote"
                >
                  <ArrowPathIcon class="mr-2 h-5 w-5" />
                  Emitir comprobantes válidos
                </BaseButton>
              </div>
            </div>

            <BaseAlert
              v-if="resultadoVisible"
              :dismissible="false"
              :type="resultadoVisible.tipo"
              class="mt-4"
              role="status"
              aria-atomic="true"
              data-testid="resultado-lote"
            >
              <p class="text-lg font-semibold">
                {{ resultadoVisible.titulo }}
              </p>
              <p class="mt-1 font-medium tabular-nums">
                {{ resultadoVisible.detalle }}
              </p>
              <p class="mt-2">
                {{ siguienteAccionLote }}
              </p>
              <BaseButton
                v-if="loteActual.bloqueo_emision"
                variant="secondary"
                size="sm"
                class="mt-3"
                @click="cargarDetalleLote(loteActual.id, true)"
              >
                Actualizar lote
              </BaseButton>
            </BaseAlert>

            <BaseAlert
              v-if="mostrarAvisoFallbackArca"
              type="warning"
              class="mt-6"
            >
              ARCA no informó la capacidad máxima por solicitud. FactuFlow
              procesó los comprobantes de a uno, por lo que pudo demorar más.
              <span v-if="motivoFallbackArca">
                Motivo técnico: {{ motivoFallbackArca }}
              </span>
            </BaseAlert>

            <BaseAlert
              v-if="loteActual.compactado_at"
              type="info"
              class="mt-6"
            >
              Este lote fue compactado el
              {{ formatDateTime(loteActual.compactado_at) }}. Se conserva el
              resumen fiscal y los comprobantes agrupados, pero ya no está
              disponible el detalle original por fila.
            </BaseAlert>

            <BaseAlert
              v-if="
                ['requiere_confirmacion', 'operacion_en_curso'].includes(
                  loteActual.control_duplicados.estado,
                )
              "
              type="warning"
              class="mt-6"
              data-testid="resumen-control-duplicados"
            >
              <div
                class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
              >
                <div>
                  <p class="font-semibold">
                    Hay coincidencias que requieren revisión
                  </p>
                  <p class="mt-1 text-sm">
                    {{ formatearNumero(loteActual.control_duplicados.cantidad_afectada) }} de
                    {{
                      pluralizar(
                        loteActual.control_duplicados.cantidad_actual,
                        "comprobante",
                        "comprobantes",
                      )
                    }}:
                    {{
                      formatImportesDuplicados(
                        loteActual.control_duplicados.importes_afectados,
                      )
                    }}.
                  </p>
                </div>
                <BaseButton
                  variant="secondary"
                  size="sm"
                  @click="abrirRevisionDuplicadosResumen"
                >
                  Revisar coincidencias
                </BaseButton>
              </div>
            </BaseAlert>

            <div
              v-if="puedeProcesar"
              :class="[
                'mt-6 rounded-xl border p-4',
                hayRevisionDuplicadosPendiente
                  ? 'border-border-subtle bg-surface-page'
                  : 'border-status-success bg-status-success-soft',
              ]"
              data-testid="totales-lote"
            >
              <div
                class="flex flex-col gap-2 md:flex-row md:items-center md:justify-between"
              >
                <div>
                  <p class="text-sm font-semibold text-brand-ink">
                    {{
                      hayRevisionDuplicadosPendiente
                        ? "Totales preparados para revisión"
                        : "Totales listos para emitir"
                    }}
                  </p>
                  <p class="mt-1 text-sm text-brand-slate">
                    <template v-if="hayRevisionDuplicadosPendiente">
                      Revisá estos importes contra el Excel y la advertencia de
                      coincidencias del lote.
                    </template>
                    <template v-else>
                      Revisá estos importes contra el Excel antes de solicitar
                      CAE.
                    </template>
                  </p>
                </div>
                <p class="text-sm font-medium text-brand-slate">
                  {{ totalesListosParaEmitir.comprobantes }} comprobantes
                </p>
              </div>

              <div class="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
                <div
                  class="rounded-lg border border-border-subtle bg-surface-card p-3"
                >
                  <p class="text-xs font-medium uppercase text-brand-slate">
                    Neto
                  </p>
                  <p class="mt-1 text-lg font-semibold text-brand-ink">
                    {{ formatMoney(totalesListosParaEmitir.neto) }}
                  </p>
                </div>
                <div
                  class="rounded-lg border border-border-subtle bg-surface-card p-3"
                >
                  <p class="text-xs font-medium uppercase text-brand-slate">
                    IVA 21 %
                  </p>
                  <p class="mt-1 text-lg font-semibold text-brand-ink">
                    {{ formatMoney(totalesListosParaEmitir.iva21) }}
                  </p>
                </div>
                <div
                  class="rounded-lg border border-border-subtle bg-surface-card p-3"
                >
                  <p class="text-xs font-medium uppercase text-brand-slate">
                    IVA 10,5 %
                  </p>
                  <p class="mt-1 text-lg font-semibold text-brand-ink">
                    {{ formatMoney(totalesListosParaEmitir.iva105) }}
                  </p>
                </div>
                <div
                  class="rounded-lg border border-border-subtle bg-surface-card p-3"
                >
                  <p class="text-xs font-medium uppercase text-brand-slate">
                    IVA 27 %
                  </p>
                  <p class="mt-1 text-lg font-semibold text-brand-ink">
                    {{ formatMoney(totalesListosParaEmitir.iva27) }}
                  </p>
                </div>
                <div
                  class="rounded-lg border border-border-subtle bg-surface-card p-3"
                >
                  <p class="text-xs font-medium uppercase text-brand-slate">
                    Total
                  </p>
                  <p class="mt-1 text-lg font-semibold text-brand-ink">
                    {{ formatMoney(totalesListosParaEmitir.total) }}
                  </p>
                </div>
              </div>
              <BaseAlert
                v-if="totalesListosParaEmitir.valoresInvalidos > 0"
                type="warning"
                class="mt-4"
              >
                Hay importes o tasas de IVA que requieren corrección en
                {{ totalesListosParaEmitir.valoresInvalidos }} comprobante(s)
                pendiente(s). Revisá el Excel y volvé a validar antes de emitir.
              </BaseAlert>
            </div>

            <div
              v-if="progresoLote?.estaActivo"
              data-testid="avance-lote"
              class="mt-6 rounded-xl border border-border-subtle bg-surface-page p-4"
            >
              <div
                class="flex flex-col gap-2 md:flex-row md:items-center md:justify-between"
              >
                <div>
                  <p class="text-sm font-medium text-brand-ink">
                    Avance del lote
                  </p>
                  <p class="mt-1 text-sm text-brand-slate">
                    {{ resumenAvanceLote }}
                  </p>
                </div>
                <p
                  v-if="esperandoResultado"
                  class="text-sm font-semibold text-brand-ink"
                >
                  Esperando el resultado final
                </p>
                <p
                  v-else
                  class="text-sm font-semibold text-primary-700"
                >
                  {{ formatearNumero(porcentajeProcesado) }} % procesado
                </p>
              </div>
              <div
                role="progressbar"
                aria-label="Comprobantes procesados"
                :aria-valuenow="mostrarBarraIndeterminada ? undefined : porcentajeProcesado"
                class="mt-3 h-3 overflow-hidden rounded-full bg-border-subtle"
                :class="{ relative: mostrarBarraIndeterminada }"
              >
                <div
                  v-if="mostrarBarraIndeterminada"
                  class="progress-indeterminate h-full rounded-full bg-primary-500/80"
                />
                <div
                  v-else
                  class="h-full rounded-full bg-primary-600 transition-all duration-500 ease-out"
                  :style="{ width: `${porcentajeProcesado}%` }"
                />
              </div>
              <div
                class="mt-3 grid gap-2 text-sm text-brand-slate md:grid-cols-[1fr_auto_auto]"
              >
                <p>{{ detalleAvanceLote }}</p>
                <p>
                  <span class="font-medium text-brand-ink">Transcurrido:</span>
                  {{ progresoLote?.transcurridoTexto || "00:00" }}
                </p>
                <p>
                  <span class="font-medium text-brand-ink">
                    Estimado restante:
                  </span>
                  {{ tiempoRestanteTexto }}
                </p>
              </div>
              <p
                v-if="mensajeResumenLotePresentacion"
                class="mt-2 text-xs text-brand-slate"
              >
                {{ mensajeResumenLotePresentacion }}
              </p>
            </div>

            <details
              class="mt-6 rounded-xl border border-border-subtle bg-surface-page p-4"
            >
              <summary
                class="cursor-pointer text-sm font-semibold text-brand-ink"
              >
                Resumen operativo completo
              </summary>
              <p class="mt-2 text-sm text-brand-slate">
                Métricas completas del lote para auditoría operativa y soporte.
              </p>
              <div class="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
                <div
                  v-for="item in resumenOperativo"
                  :key="item.label"
                  class="rounded-lg border border-border-subtle bg-surface-card p-4"
                >
                  <div class="flex items-start justify-between gap-2">
                    <p class="text-sm font-medium text-brand-slate">
                      {{ item.label }}
                    </p>
                    <InformationCircleIcon
                      class="h-4 w-4 flex-shrink-0 text-brand-slate"
                      :title="item.hint"
                    />
                  </div>
                  <p class="mt-3 text-3xl font-bold text-brand-ink">
                    {{ item.value }}
                  </p>
                </div>
              </div>
            </details>
            <details
              v-if="
                loteActual.verificacion ||
                  totalPendientesResolucion > 0 ||
                  hayPendientesResolucionVisibles
              "
              data-testid="resolucion-pendientes-lote"
              :open="resolucionPendientesAbierta"
              class="mt-6 rounded-xl border border-amber-200 bg-amber-50 p-4"
              @toggle="actualizarResolucionPendientesAbierta"
            >
              <summary class="cursor-pointer list-none">
                <div
                  class="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between"
                >
                  <div>
                    <p class="text-sm font-semibold text-amber-950">
                      Resolver pendientes del lote
                    </p>
                    <p class="mt-1 text-sm text-amber-900">
                      Revisá los comprobantes antes de decidir si corresponde emitirlos, descartarlos o registrar una emisión externa.
                    </p>
                  </div>
                  <div
                    class="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-end"
                  >
                    <p class="text-sm font-medium text-amber-900">
                      <template v-if="loteActual.verificacion">
                        {{ pluralizar(loteActual.verificacion.pendientes, "pendiente de verificación", "pendientes de verificación") }} en la operación
                      </template>
                      <template v-else>
                        {{ pluralizar(totalPendientesResolucion, "pendiente en el lote", "pendientes en el lote") }}
                        <template v-if="detalleComprobantesAbierto">
                          · {{ formatearNumero(gruposDescartablesVisibles.length + gruposRequierenReconciliacionVisibles.length) }} en esta página
                        </template>
                      </template>
                    </p>
                    <span
                      class="inline-flex items-center justify-center rounded-full border border-amber-300 bg-white px-3 py-1 text-xs font-semibold text-amber-950"
                    >
                      {{ resolucionPendientesAbierta ? "Cerrar" : "Abrir" }}
                      resolución
                    </span>
                  </div>
                </div>
              </summary>

              <div
                v-if="loteActual.verificacion"
                class="mt-4"
              >
                <p
                  class="text-sm text-amber-950"
                  role="status"
                >
                  {{ resumenVerificacion(loteActual.verificacion) }}
                </p>
                <p class="mt-1 text-sm text-amber-900">
                  <template v-if="loteActual.verificacion.en_curso">
                    Verificación en curso. Podés cerrar esta pantalla y volver más tarde.
                  </template>
                  <template v-else>
                    Consultá el estado en ARCA sin emitir comprobantes.
                  </template>
                </p>
                <BaseButton
                  class="mt-3"
                  size="sm"
                  :disabled="verificando || loteActual.verificacion.en_curso"
                  @click="verificarEstadoLote"
                >
                  {{
                    verificando || loteActual.verificacion.en_curso
                      ? "Verificando…"
                      : siguienteVerificacion
                        ? "Continuar verificación"
                        : "Verificar estado"
                  }}
                </BaseButton>
                <ReanudarTramoLote
                  v-if="empresaActivaId && resolucionPendientesAbierta && !loadingLotes && !verificando && !loteActual.verificacion.en_curso && !siguienteVerificacion && loteActual.verificacion.pendientes > 0"
                  :key="[empresaActivaId, loteActual.id, loteActual.verificacion.operacion_id, loteActual.verificacion.pendientes].join('-')"
                  :lote-id="loteActual.id"
                  :operacion-id="loteActual.verificacion.operacion_id"
                  :crear-clave="crearIdempotencyKey"
                  @actualizar="actualizarTrasReanudacion"
                />
              </div>

              <RemanenteLote
                v-if="empresaActivaId && resolucionPendientesAbierta && origenRemanente"
                :key="[empresaActivaId, loteActual.id, origenRemanente].join('-')"
                ref="revisionRemanente"
                :lote-id="loteActual.id"
                :operacion-id="origenRemanente"
                :cerrado="!loteActual.verificacion"
                :ocupado="resolviendoLote !== null || loadingLotes"
                @revisar="revisandoRemanente = $event"
                @confirmar="confirmarRemanente"
              />

              <p
                v-if="!loteActual.verificacion && gruposRequierenReconciliacionVisibles.some(grupo => grupo.verificacion_propia)"
                class="mt-4 text-sm text-amber-950"
              >
                Hay un envío propio cuya evidencia requiere revisión. Consultá al responsable de la instalación antes de reintentar.
              </p>

              <p class="mt-4 text-sm text-amber-900">
                <template v-if="origenRemanente">
                  Para emitir solo los que nunca se enviaron a ARCA, usá la revisión de comprobantes sin enviar.
                </template>
                Reconciliá solo los que verificaste como autorizados en ARCA Web.
                Descartá únicamente los que no deban emitirse desde este lote.
              </p>

              <BaseAlert
                v-if="
                  hayPendientesResolucionVisibles && !detalleComprobantesAbierto
                "
                type="warning"
                class="mt-4"
              >
                Abrí el detalle de comprobantes para ver qué filas visibles
                quedan alcanzadas antes de descartar o reconciliar.
              </BaseAlert>

              <div class="mt-4 grid gap-4 xl:grid-cols-3">
                <div class="rounded-lg border border-amber-100 bg-white p-4">
                  <p class="text-sm font-semibold text-gray-900">
                    {{ origenRemanente ? "Reintento general" : "Reintentar fallidos" }}
                  </p>
                  <p class="mt-1 text-sm text-gray-600">
                    {{ alcanceReintento }} Requiere confirmar la fecha fiscal.
                  </p>
                  <BaseButton
                    class="mt-4 w-full"
                    size="sm"
                    :loading="!revisandoRemanente && resolviendoLote === 'reintentar'"
                    :disabled="
                      revisandoRemanente || !hayFallidosParaReintentar || resolviendoLote !== null
                    "
                    @click="solicitarConfirmacionReintentoFallidos"
                  >
                    <ArrowPathIcon class="mr-2 h-4 w-4" />
                    {{ etiquetaReintento }}
                  </BaseButton>
                </div>

                <div class="rounded-lg border border-amber-100 bg-white p-4">
                  <p class="text-sm font-semibold text-gray-900">
                    Descartar visibles
                  </p>
                  <p class="mt-1 text-sm text-gray-600">
                    Cierra los comprobantes pendientes visibles sin emitirlos.
                    No se usa para comprobantes inciertos.
                  </p>
                  <textarea
                    v-model="motivoDescartar"
                    rows="3"
                    class="mt-3 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-transparent focus:outline-none focus:ring-2 focus:ring-primary-500"
                    placeholder="Motivo operativo"
                    :disabled="
                      !detalleComprobantesAbierto || resolviendoLote !== null
                    "
                  />
                  <BaseButton
                    class="mt-3 w-full"
                    size="sm"
                    variant="secondary"
                    :loading="resolviendoLote === 'descartar'"
                    :disabled="
                      !puedeDescartarVisibles || resolviendoLote !== null
                    "
                    @click="descartarGruposVisibles"
                  >
                    <ExclamationTriangleIcon class="mr-2 h-4 w-4" />
                    Descartar visibles
                  </BaseButton>
                </div>

                <div class="rounded-lg border border-amber-100 bg-white p-4">
                  <p class="text-sm font-semibold text-gray-900">
                    Reconciliar ARCA Web
                  </p>
                  <p class="mt-1 text-sm text-gray-600">
                    Vincula un comprobante emitido manualmente si ARCA confirma
                    tipo, punto de venta, número, fecha, total y CAE.
                  </p>
                  <div class="mt-3 space-y-3">
                    <BaseSelect
                      v-model="externoGrupoId"
                      label="Comprobante visible"
                      :options="grupoExternoOptions"
                      :disabled="
                        !detalleComprobantesAbierto || resolviendoLote !== null
                      "
                    />
                    <BaseInput
                      v-model="externoNumero"
                      type="number"
                      min="1"
                      label="Número autorizado"
                      placeholder="Ej. 1234"
                      :disabled="
                        !detalleComprobantesAbierto || resolviendoLote !== null
                      "
                    />
                    <BaseInput
                      v-model="externoCae"
                      label="CAE informado"
                      placeholder="Opcional"
                      :disabled="
                        !detalleComprobantesAbierto || resolviendoLote !== null
                      "
                    />
                    <textarea
                      v-model="externoMotivo"
                      rows="3"
                      class="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-transparent focus:outline-none focus:ring-2 focus:ring-primary-500"
                      placeholder="Motivo operativo"
                      :disabled="
                        !detalleComprobantesAbierto || resolviendoLote !== null
                      "
                    />
                  </div>
                  <BaseButton
                    class="mt-3 w-full"
                    size="sm"
                    :loading="resolviendoLote === 'reconciliar'"
                    :disabled="
                      !puedeReconciliarExterno || resolviendoLote !== null
                    "
                    @click="reconciliarExterno"
                  >
                    <CheckCircleIcon class="mr-2 h-4 w-4" />
                    Reconciliar comprobante
                  </BaseButton>
                </div>
              </div>
            </details>

            <div
              v-if="puedeCompactarLote || puedeEliminarLote"
              class="mt-6 rounded-xl border border-gray-200 bg-gray-50 p-4"
            >
              <p class="text-sm font-semibold text-gray-900">
                Limpieza de almacenamiento
              </p>
              <p class="mt-1 text-sm text-gray-600">
                Estas acciones reducen espacio local sin emitir comprobantes.
                Compactar conserva el lote cerrado; eliminar solo aplica cuando
                no existe emisión ni incertidumbre fiscal.
              </p>
              <div class="mt-4 grid gap-4 lg:grid-cols-2">
                <div
                  v-if="puedeCompactarLote"
                  class="rounded-lg border border-gray-200 bg-white p-4"
                >
                  <p class="text-sm font-medium text-gray-900">
                    Compactar lote cerrado
                  </p>
                  <p class="mt-2 text-sm text-gray-600">
                    Elimina el detalle por fila del Excel para ahorrar espacio.
                    El popup siguiente muestra las consecuencias antes de
                    confirmar.
                  </p>
                  <BaseButton
                    class="mt-3 w-full"
                    size="sm"
                    variant="secondary"
                    :loading="resolviendoLote === 'compactar'"
                    :disabled="resolviendoLote !== null"
                    @click="mostrarConfirmacionCompactar = true"
                  >
                    <ArchiveBoxIcon class="mr-2 h-4 w-4" />
                    Compactar detalle
                  </BaseButton>
                </div>

                <div
                  v-if="puedeEliminarLote"
                  class="rounded-lg border border-red-100 bg-white p-4"
                >
                  <p class="text-sm font-medium text-gray-900">
                    Eliminar lote sin emisión
                  </p>
                  <textarea
                    v-model="motivoEliminar"
                    rows="3"
                    class="mt-3 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-transparent focus:outline-none focus:ring-2 focus:ring-primary-500"
                    placeholder="Motivo de eliminación"
                  />
                  <BaseButton
                    class="mt-3 w-full"
                    size="sm"
                    variant="danger"
                    :loading="resolviendoLote === 'eliminar'"
                    :disabled="
                      motivoEliminar.trim().length < 3 ||
                        resolviendoLote !== null
                    "
                    @click="eliminarLote"
                  >
                    <TrashIcon class="mr-2 h-4 w-4" />
                    Eliminar lote
                  </BaseButton>
                </div>
              </div>
            </div>

            <BaseAlert
              v-if="necesitaCorreccion"
              type="warning"
              class="mt-6"
            >
              Hay comprobantes observados. Descargá el archivo observado para
              ver fila por fila qué debés corregir antes de volver a subir el
              Excel.
            </BaseAlert>

            <details
              data-testid="detalle-comprobantes-lote"
              :open="detalleComprobantesAbierto"
              class="mt-6 rounded-xl border border-border-subtle bg-surface-page p-4"
              @toggle="actualizarDetalleComprobantesAbierto"
            >
              <summary
                class="cursor-pointer text-sm font-semibold text-brand-ink"
              >
                Detalle de comprobantes
              </summary>
              <p class="mt-2 text-sm text-brand-slate">
                Abrí este detalle para revisar comprobantes, filtros y
                observaciones por comprobante.
              </p>
              <div
                class="mt-4 flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between"
              >
                <div>
                  <p class="text-sm font-semibold text-gray-900">
                    Listado paginado
                  </p>
                  <p class="mt-1 text-sm text-gray-600">
                    {{ resumenPaginacionGrupos }} El resumen fiscal considera el
                    lote completo.
                  </p>
                </div>
                <BaseSelect
                  v-model="grupoEstadoFiltro"
                  class="w-full lg:max-w-xs"
                  label="Filtrar por estado"
                  :options="estadosGruposOptions"
                  @update:model-value="cambiarFiltroGrupos"
                />
              </div>

              <div
                v-if="loadingGruposLote"
                class="mt-6 flex justify-center py-10"
              >
                <BaseSpinner />
              </div>

              <div
                v-else-if="gruposLote.length > 0"
                class="mt-6 overflow-x-auto"
              >
                <table class="min-w-full divide-y divide-gray-200">
                  <thead class="bg-gray-50">
                    <tr>
                      <th
                        class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-600"
                      >
                        Ref
                      </th>
                      <th
                        class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-600"
                      >
                        Receptor
                      </th>
                      <th
                        class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-600"
                      >
                        Tipo / PV
                      </th>
                      <th
                        class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-600"
                      >
                        Fecha fiscal
                      </th>
                      <th
                        class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-600"
                      >
                        Descripción facturada
                      </th>
                      <th
                        class="px-4 py-3 text-right text-xs font-medium uppercase tracking-wide text-gray-600"
                      >
                        Total estimado
                      </th>
                      <th
                        class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-600"
                      >
                        Estado
                      </th>
                      <th
                        class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-600"
                      >
                        Observación principal
                      </th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-gray-200 bg-white">
                    <tr
                      v-for="grupo in gruposLote"
                      :key="grupo.id"
                      class="hover:bg-gray-50"
                    >
                      <td class="px-4 py-3 text-sm font-medium text-gray-900">
                        {{ grupo.comprobante_ref }}
                      </td>
                      <td class="px-4 py-3 text-sm text-gray-700">
                        <p>
                          {{
                            grupo.cliente_razon_social || "A consumidor final"
                          }}
                        </p>
                        <p class="text-xs text-gray-500">
                          {{ grupo.cliente_documento || "Sin documento" }}
                        </p>
                      </td>
                      <td class="px-4 py-3 text-sm text-gray-700">
                        <p>Tipo {{ grupo.tipo_comprobante || "-" }}</p>
                        <p class="text-xs text-gray-500">
                          {{ formatConcepto(grupo.concepto) }}
                        </p>
                        <p class="text-xs text-gray-500">
                          Punto de venta {{ grupo.punto_venta_numero || "-" }}
                        </p>
                      </td>
                      <td class="px-4 py-3 text-sm text-gray-700">
                        <p>Emisión {{ formatDate(grupo.fecha_emision) }}</p>
                        <p
                          v-if="
                            grupo.fecha_servicio_desde ||
                              grupo.fecha_servicio_hasta
                          "
                          class="text-xs text-gray-500"
                        >
                          Servicio
                          {{ formatDate(grupo.fecha_servicio_desde) }} -
                          {{ formatDate(grupo.fecha_servicio_hasta) }}
                        </p>
                      </td>
                      <td class="px-4 py-3 text-sm text-gray-700">
                        {{ descripcionFacturada(grupo) }}
                      </td>
                      <td
                        class="px-4 py-3 text-right text-sm font-medium text-gray-900"
                      >
                        {{ formatMoney(grupo.total_estimado) }}
                      </td>
                      <td class="px-4 py-3 text-sm">
                        <span
                          :class="[
                            'inline-flex rounded-full px-3 py-1 text-xs font-semibold',
                            grupo.sin_enviar_en_operacion
                              ? 'bg-amber-50 text-amber-900'
                              : ESTADOS_GRUPO_COLOR[grupo.estado] || 'bg-gray-50 text-gray-700',
                          ]"
                        >
                          {{
                            grupo.sin_enviar_en_operacion
                              ? "Sin enviar"
                              : ESTADOS_GRUPO_NOMBRES[grupo.estado] || grupo.estado
                          }}
                        </span>
                      </td>
                      <td class="px-4 py-3 text-sm text-gray-600">
                        {{ mensajePrincipalGrupo(grupo) }}
                      </td>
                    </tr>
                  </tbody>
                </table>
                <Pagination
                  v-if="gruposLoteTotalPages > 1"
                  :current-page="gruposLotePage"
                  :total-pages="gruposLoteTotalPages"
                  :per-page="gruposLotePerPage"
                  :total="gruposLoteTotal"
                  @update:current-page="cambiarPaginaGrupos"
                />
              </div>

              <div
                v-else
                class="mt-6"
              >
                <BaseEmpty
                  title="Sin comprobantes para mostrar"
                  message="Cambiá el filtro de estado para revisar otros comprobantes del lote."
                  :icon="DocumentDuplicateIcon"
                />
              </div>
            </details>
          </BaseCard>
        </template>

        <BaseCard v-else>
          <BaseEmpty
            title="Todavía no hay un lote seleccionado"
            message="Descargá la plantilla, subí el Excel y validá el archivo para ver el resumen completo acá."
            :icon="DocumentDuplicateIcon"
          />
        </BaseCard>
      </div>

      <BaseCard>
        <template #header>
          <div class="flex items-start justify-between gap-3">
            <div>
              <span>Lotes recientes</span>
              <p class="mt-1 text-xs font-normal text-brand-slate">
                Historial compacto para cambiar de lote sin distraer del activo.
              </p>
            </div>
            <button
              data-testid="actualizar-lotes-recientes"
              class="text-sm font-medium text-primary-700 hover:text-primary-800"
              @click="cargarLotes()"
            >
              Actualizar
            </button>
          </div>
        </template>

        <div
          v-if="loadingLotes && lotes.length === 0"
          class="flex justify-center py-10"
        >
          <BaseSpinner />
        </div>

        <div
          v-else-if="lotes.length > 0"
          data-testid="lotes-recientes-lista"
          class="space-y-2"
        >
          <button
            v-for="lote in lotes"
            :key="lote.id"
            :data-testid="`lote-reciente-${lote.id}`"
            :class="[
              'w-full rounded-lg border p-3 text-left transition-colors hover:border-primary-200 hover:bg-primary-50',
              loteActual?.id === lote.id
                ? 'border-primary-300 bg-primary-50'
                : 'border-border-subtle bg-surface-card',
            ]"
            @click="cargarDetalleLote(lote.id)"
          >
            <div class="flex items-start justify-between gap-3">
              <div class="min-w-0">
                <p class="truncate text-sm font-semibold text-brand-ink">
                  {{ lote.nombre_archivo }}
                </p>
                <p class="mt-1 text-xs text-brand-slate">
                  Cargado {{ formatDateTime(lote.created_at) }}
                </p>
              </div>
              <span
                :class="[
                  'inline-flex flex-shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold',
                  ESTADOS_LOTE_COLOR[lote.estado] ||
                    'bg-gray-100 text-gray-800',
                ]"
              >
                {{ ESTADOS_LOTE_NOMBRES[lote.estado] || lote.estado }}
              </span>
            </div>

            <div
              class="mt-3 flex items-center justify-between gap-3 rounded-md bg-surface-page px-3 py-2"
            >
              <span class="text-xs font-medium uppercase text-brand-slate">
                Métrica principal
              </span>
              <span class="text-sm font-semibold text-brand-ink">
                {{ resumenPrincipalLote(lote) }}
              </span>
            </div>
          </button>
        </div>

        <BaseEmpty v-else>
          <DocumentDuplicateIcon class="mx-auto mb-4 h-12 w-12 text-gray-400" />
          <p class="text-gray-600">
            Todavía no se cargaron lotes para esta empresa.
          </p>
        </BaseEmpty>
      </BaseCard>
    </div>

    <ConfirmDialog
      :show="mostrarConfirmacionFechaFiscal"
      title="Confirmar fecha fiscal"
      :message="mensajeConfirmacionFechaFiscalLote"
      confirm-text="Emitir con esta fecha"
      cancel-text="Volver a revisar"
      variant="danger"
      @confirm="procesarLote"
      @cancel="mostrarConfirmacionFechaFiscal = false"
    />
    <ConfirmDialog
      :show="mostrarConfirmacionReintentoFallidos"
      title="Confirmar reintento"
      :message="mensajeConfirmacionReintentoFallidos"
      :confirm-text="etiquetaReintento"
      cancel-text="Volver a revisar"
      variant="danger"
      @confirm="reintentarFallidos()"
      @cancel="mostrarConfirmacionReintentoFallidos = false"
    />
    <DuplicadosLoteDialog
      :show="mostrarConfirmacionDuplicadoLogico"
      :control="controlDuplicadosDialogo"
      :acceptance-available="!!aceptacionDuplicadoPendiente"
      :loading="procesandoLote || resolviendoLote === 'reintentar'"
      :details="detalleCoincidencias"
      :details-loading="loadingDetalleCoincidencias"
      @review="volverARevisarDuplicados"
      @accept="confirmarDuplicadoLogicoLote"
      @request-details="cargarDetalleCoincidencias"
    />
    <ConfirmDialog
      :show="mostrarConfirmacionCompactar"
      title="Compactar lote"
      :message="mensajeConfirmacionCompactar"
      confirm-text="Compactar"
      cancel-text="Cancelar"
      variant="danger"
      @confirm="compactarLote"
      @cancel="mostrarConfirmacionCompactar = false"
    />
  </div>
</template>

<style scoped>
.progress-indeterminate {
  animation: lote-progress-indeterminate 1.2s ease-in-out infinite;
  transform: translateX(-100%);
  width: 40%;
}

@keyframes lote-progress-indeterminate {
  0% {
    transform: translateX(-100%);
  }

  100% {
    transform: translateX(250%);
  }
}
</style>
