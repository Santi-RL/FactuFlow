<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import { isAxiosError } from "axios";
import BaseButton from "@/components/ui/BaseButton.vue";
import {
  formatearFecha,
  formatearMoneda,
  formatearNumero,
} from "@/composables/useFormatters";
import lotes from "@/services/lotes-comprobantes.service";
import { TIPOS_COMPROBANTE_NOMBRES } from "@/types/comprobante";
import type { PlanRemanente } from "@/types/lote-comprobante";

const props = defineProps<{
  loteId: number;
  operacionId: number;
  cerrado: boolean;
  ocupado: boolean;
}>();
const emit = defineEmits<{
  confirmar: [plan: PlanRemanente, evento: Event];
  revisar: [abierto: boolean];
}>();
const plan = ref<PlanRemanente | null>(null);
const aviso = ref("");
const cargando = ref(false);
const titulo = ref<HTMLElement | null>(null);
const inicio = ref<HTMLElement | null>(null);
const conceptos: Record<number, string> = {
  1: "Productos",
  2: "Servicios",
  3: "Productos y servicios",
};
let consulta = 0;
onBeforeUnmount(() => {
  consulta++;
  emit("revisar", false);
});

async function revisar(enfocar = true) {
  const id = ++consulta;
  cargando.value = true;
  aviso.value = "";
  plan.value = null;
  emit("revisar", true);
  try {
    const p = await lotes.planRemanente(props.loteId, props.operacionId);
    if (id !== consulta) return;
    const ids = p.comprobantes.map((c) => c.grupo_id);
    if (
      p.lote_id !== props.loteId ||
      p.operacion_id !== props.operacionId ||
      !ids.length ||
      new Set(ids).size !== ids.length ||
      p.comprobantes.some(
        (c) =>
          !Number.isSafeInteger(c.grupo_id) ||
          c.grupo_id < 1 ||
          !c.filas.length ||
          !conceptos[c.concepto] ||
          !c.descripciones.length ||
          p.totales_por_moneda[c.moneda] == null,
      ) ||
      (props.cerrado &&
        !p.bloqueo &&
        (!p.confirmacion_fecha_fiscal || !p.mensaje_confirmacion_fecha_fiscal))
    )
      throw new Error();
    plan.value = p;
    await nextTick();
    if (enfocar && id === consulta) titulo.value?.focus();
  } catch (error) {
    if (id !== consulta) return;
    emit("revisar", false);
    const detalle = isAxiosError(error) && error.response?.data?.detail;
    aviso.value =
      typeof detalle === "string"
        ? detalle
        : "No se pudo revisar la selección. Actualizá el lote y volvé a intentarlo.";
  } finally {
    if (id === consulta) cargando.value = false;
  }
}

watch(
  () => props.cerrado,
  () => {
    if (plan.value || cargando.value) void revisar(false);
  },
);

const bloqueo = ref<HTMLElement | null>(null);
async function invalidar(motivo: string) {
  if (!plan.value) return;
  plan.value = {
    ...plan.value,
    bloqueo: motivo + " Cerrá la revisión y volvé a consultar el lote.",
    confirmacion_fecha_fiscal: null,
    mensaje_confirmacion_fecha_fiscal: null,
  };
  await nextTick();
  bloqueo.value?.focus();
}
defineExpose({ invalidar });

async function cerrar() {
  plan.value = null;
  emit("revisar", false);
  await nextTick();
  inicio.value?.querySelector("button")?.focus();
}
</script>

<template>
  <div
    ref="inicio"
    class="mt-4 text-sm text-amber-950"
  >
    <BaseButton
      v-if="!plan"
      variant="secondary"
      size="sm"
      :disabled="ocupado"
      :loading="cargando"
      @click="revisar()"
    >
      Revisar comprobantes sin enviar
    </BaseButton>
    <p
      v-if="aviso"
      class="mt-2"
      role="alert"
    >
      {{ aviso }}
    </p>
    <section
      v-if="plan"
      aria-labelledby="titulo-remanente"
      class="border-y border-amber-300 py-4"
    >
      <h4
        id="titulo-remanente"
        ref="titulo"
        tabindex="-1"
        class="text-base font-semibold"
      >
        {{ formatearNumero(plan.comprobantes.length) }}
        {{
          plan.comprobantes.length === 1
            ? "comprobante sin enviar"
            : "comprobantes sin enviar"
        }}
      </h4>
      <p class="mt-1">
        Solo se incluyen los que nunca se enviaron a ARCA, de todas las páginas
        del lote. Se mantienen las fechas y los datos originales.
      </p>
      <ul class="my-3 divide-y divide-amber-200">
        <li
          v-for="c in plan.comprobantes"
          :key="c.grupo_id"
          class="flex flex-wrap justify-between gap-2 py-2"
        >
          <div class="min-w-0 flex-1 basis-56 break-words">
            <strong>{{ c.receptor }} ·
              {{
                TIPOS_COMPROBANTE_NOMBRES[c.tipo_comprobante] ||
                  "Tipo " + c.tipo_comprobante
              }}</strong>
            <p>
              Emisión {{ formatearFecha(c.fecha_emision) }} · Punto de venta
              {{ String(c.punto_venta).padStart(4, "0") }}
            </p>
            <p>
              {{ c.referencia }} · {{ c.filas.length === 1 ? "Fila" : "Filas" }}
              {{ c.filas.join(", ") }} del Excel
            </p>
            <p>
              {{ conceptos[c.concepto] }} · {{ c.descripciones.join(" · ") }}
            </p>
            <p v-if="c.fecha_servicio_desde && c.fecha_servicio_hasta">
              Del {{ formatearFecha(c.fecha_servicio_desde) }} al
              {{ formatearFecha(c.fecha_servicio_hasta) }}
            </p>
            <p v-if="c.fecha_vto_pago">
              Vencimiento {{ formatearFecha(c.fecha_vto_pago) }}
            </p>
          </div>
          <span class="font-medium tabular-nums">{{
            formatearMoneda(c.total, c.moneda)
          }}</span>
        </li>
      </ul>
      <p
        v-for="(importe, moneda) in plan.totales_por_moneda"
        :key="moneda"
        class="font-semibold tabular-nums"
      >
        Total sin enviar {{ formatearMoneda(importe, String(moneda)) }}
      </p>
      <p
        ref="bloqueo"
        tabindex="-1"
        class="my-3"
        role="status"
      >
        {{
          plan.bloqueo ||
            (cerrado
              ? plan.mensaje_confirmacion_fecha_fiscal
              : "Para emitir, primero completá la verificación del lote.")
        }}
      </p>
      <div class="flex flex-wrap gap-2">
        <BaseButton
          variant="secondary"
          :disabled="ocupado"
          @click="cerrar"
        >
          Cerrar revisión
        </BaseButton>
        <BaseButton
          v-if="
            cerrado &&
              !plan.bloqueo &&
              plan.confirmacion_fecha_fiscal &&
              plan.mensaje_confirmacion_fecha_fiscal
          "
          :loading="ocupado"
          @click="emit('confirmar', plan, $event)"
        >
          Confirmar y emitir solo esta selección
        </BaseButton>
      </div>
    </section>
  </div>
</template>
