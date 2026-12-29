<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from "vue";
import { isAxiosError } from "axios";
import BaseButton from "@/components/ui/BaseButton.vue";
import {
  formatearFecha,
  formatearMoneda,
  formatearNumero,
} from "@/composables/useFormatters";
import lotes from "@/services/lotes-comprobantes.service";
import { TIPOS_COMPROBANTE_NOMBRES } from "@/types/comprobante";
import type {
  PlanReanudacion,
  VerificacionLote,
} from "@/types/lote-comprobante";

const props = defineProps<{
  loteId: number;
  operacionId: number;
  crearClave: () => string;
}>();
const emit = defineEmits<{ actualizar: [estado: VerificacionLote] }>();
const plan = ref<PlanReanudacion | null>(null);
const aviso = ref("");
const ocupado = ref(false);
const titulo = ref<HTMLElement | null>(null);
const inicio = ref<HTMLElement | null>(null);
const conceptos: Record<number, string> = {
  1: "Productos",
  2: "Servicios",
  3: "Productos y servicios",
};
let vigente = true;
onBeforeUnmount(() => {
  vigente = false;
});

function mensaje(error: unknown, alternativa: string) {
  const detalle = isAxiosError(error) && error.response?.data?.detail;
  if (typeof detalle === "string") return detalle;
  return typeof detalle?.mensaje === "string" ? detalle.mensaje : alternativa;
}

async function revisar() {
  if (ocupado.value) return;
  ocupado.value = true;
  aviso.value = "";
  try {
    const p = await lotes.planReanudacion(props.loteId, props.operacionId);
    if (!vigente) return;
    if (p.lote_id !== props.loteId || p.operacion_id !== props.operacionId)
      throw new Error();
    const desde = p.primer_numero_a_enviar;
    const hasta = p.ultimo_numero_a_enviar;
    if (p.requiere_verificacion || !desde || !hasta) {
      aviso.value =
        "Primero verificá los comprobantes que ARCA ya autorizó. No se envió nada.";
      return;
    }
    if (
      p.requiere_verificacion !== false ||
      !p.huella ||
      !p.mensaje_confirmacion ||
      !p.comprobantes.length ||
      p.comprobantes.length !== hasta - desde + 1 ||
      p.comprobantes.some(
        (c, i) =>
          c.numero !== desde + i ||
          !conceptos[c.concepto] ||
          !c.descripciones.length ||
          p.totales_por_moneda[c.moneda] == null,
      )
    )
      throw new Error();
    plan.value = p;
    await nextTick();
    titulo.value?.focus();
  } catch (error) {
    if (vigente)
      aviso.value = mensaje(
        error,
        "No se pudo comprobar el tramo. Verificá el estado del lote.",
      );
  } finally {
    ocupado.value = false;
  }
}

async function cerrar() {
  plan.value = null;
  await nextTick();
  inicio.value?.querySelector("button")?.focus();
}

async function confirmar() {
  const actual = plan.value;
  if (!actual || ocupado.value || !vigente) return;
  ocupado.value = true;
  try {
    const estado = await lotes.reanudarTramo(actual, props.crearClave());
    if (vigente) emit("actualizar", estado);
  } catch (error) {
    if (vigente)
      aviso.value = mensaje(
        error,
        "No se pudo confirmar el resultado. Verificá el lote antes de continuar.",
      );
  } finally {
    ocupado.value = false;
    if (vigente) await cerrar();
  }
}
</script>

<template>
  <div
    ref="inicio"
    class="mt-3 text-sm text-amber-950"
  >
    <BaseButton
      v-if="!plan"
      variant="secondary"
      size="sm"
      :loading="ocupado"
      @click="revisar"
    >
      Revisar numeración reservada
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
      aria-labelledby="titulo-tramo"
      class="border-t border-amber-300 pt-4"
    >
      <h4
        id="titulo-tramo"
        ref="titulo"
        tabindex="-1"
        class="text-base font-semibold"
      >
        {{ TIPOS_COMPROBANTE_NOMBRES[plan.tipo_comprobante] }} ·
        {{ formatearFecha(plan.fecha_emision) }} · Punto de venta
        {{ String(plan.punto_venta).padStart(4, "0") }}
      </h4>
      <p class="mt-1">
        Se mantienen los números y los datos originales. Vas a emitir
        {{
          plan.comprobantes.length === 1
            ? "un comprobante"
            : formatearNumero(plan.comprobantes.length) + " comprobantes"
        }}.
      </p>
      <ul class="my-3 divide-y divide-amber-200">
        <li
          v-for="c in plan.comprobantes"
          :key="c.numero"
          class="flex flex-wrap justify-between gap-2 py-2"
        >
          <div class="min-w-0 flex-1 basis-52 break-words">
            <strong>N.º {{ String(c.numero).padStart(8, "0") }} ·
              {{ c.receptor }}</strong>
            <p>
              {{ conceptos[c.concepto] }} · {{ c.descripciones.join(" · ") }}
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
        Total del tramo {{ formatearMoneda(importe, String(moneda)) }}
      </p>
      <p class="my-3">
        {{ plan.mensaje_confirmacion }}
      </p>
      <div class="flex flex-wrap gap-2">
        <BaseButton
          variant="secondary"
          :disabled="ocupado"
          @click="cerrar"
        >
          Cancelar
        </BaseButton>
        <BaseButton
          :loading="ocupado"
          @click="confirmar"
        >
          Confirmar y emitir este tramo
        </BaseButton>
      </div>
    </section>
  </div>
</template>
