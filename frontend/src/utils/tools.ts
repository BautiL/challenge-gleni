import type { DwellingType, ToolInvocationStatus } from '../types/chat';

const TOOL_ACTIVITY_LABELS: Record<string, string> = {
  find_veterinarians: 'Buscando veterinarias cercanas…',
  find_adoption_centers: 'Buscando veterinarias cercanas…',
  list_social_accounts: 'Consultando cuentas verificadas…',
  query_pet_care: 'Revisando guías de cuidado…',
};

const TOOL_LABELS: Record<string, string> = {
  find_veterinarians: 'Veterinarias',
  find_adoption_centers: 'Veterinarias',
  list_social_accounts: 'Cuentas de redes',
  query_pet_care: 'Guías de cuidado',
};

export const TOOL_STATUS_LABELS: Record<ToolInvocationStatus, string> = {
  PENDING: 'pendiente',
  APPROVED: 'aprobada',
  REJECTED: 'rechazada',
  EXECUTED: 'completada',
  FAILED: 'falló',
};

export const DWELLING_OPTIONS: ReadonlyArray<{
  value: DwellingType;
  label: string;
}> = [
  { value: 'SMALL_APARTMENT', label: 'Departamento chico' },
  { value: 'LARGE_APARTMENT', label: 'Departamento grande' },
  { value: 'HOUSE_NO_YARD', label: 'Casa sin patio' },
  { value: 'HOUSE_WITH_YARD', label: 'Casa con patio' },
];

export function toolActivityLabel(toolName: string): string {
  return TOOL_ACTIVITY_LABELS[toolName] ?? 'Ejecutando una herramienta…';
}

export function toolLabel(toolName: string): string {
  return TOOL_LABELS[toolName] ?? toolName;
}

export function dwellingLabel(dwellingType: DwellingType | null): string {
  const option = DWELLING_OPTIONS.find(
    (candidate) => candidate.value === dwellingType,
  );
  return option?.label ?? 'Sin definir';
}
