import {
  useEffect,
  useState,
  type FormEvent,
} from 'react';
import {
  Check,
  Home,
  Loader2,
  LocateFixed,
  MapPin,
  Save,
  Trash2,
  X,
} from 'lucide-react';
import { describeLocation } from '../utils/format';
import { DWELLING_OPTIONS } from '../utils/tools';
import type { GeolocationStatus } from '../hooks/useGeolocation';
import type {
  AdopterContext,
  DwellingType,
  HouseholdProfile,
} from '../types/chat';

const BOOLEAN_OPTIONS: ReadonlyArray<{ label: string; value: boolean | null }> = [
  { label: 'Sin definir', value: null },
  { label: 'Sí', value: true },
  { label: 'No', value: false },
];

interface BooleanFieldProps {
  label: string;
  value: boolean | null;
  onChange: (value: boolean | null) => void;
  disabled: boolean;
}

function BooleanField({ label, value, onChange, disabled }: BooleanFieldProps) {
  return (
    <div>
      <p className="text-xs font-medium text-stone-600">{label}</p>
      <div
        role="group"
        aria-label={label}
        className="mt-1.5 grid grid-cols-3 gap-1 rounded-lg bg-stone-100 p-1"
      >
        {BOOLEAN_OPTIONS.map((option) => {
          const active = value === option.value;
          return (
            <button
              key={option.label}
              type="button"
              aria-pressed={active}
              disabled={disabled}
              onClick={() => onChange(option.value)}
              className={`rounded-md px-2 py-1.5 text-xs font-medium transition disabled:cursor-not-allowed disabled:opacity-60 ${
                active
                  ? 'bg-white text-emerald-700 shadow-sm'
                  : 'text-stone-500 hover:text-stone-700'
              }`}
            >
              {option.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

interface AdopterContextDrawerProps {
  context: AdopterContext;
  isSaving: boolean;
  isStreaming: boolean;
  geoStatus: GeolocationStatus;
  geoError: string | null;
  onSaveHousehold: (household: HouseholdProfile) => Promise<void>;
  onShareLocation: (reference: string) => Promise<void>;
  onClearLocation: () => Promise<void>;
  onClose?: () => void;
}

/**
 * Side panel / mobile drawer where the adopter shares GPS coordinates and the
 * household profile. Every change is persisted with
 * ``PATCH /conversations/{id}/context``.
 */
export function AdopterContextDrawer({
  context,
  isSaving,
  isStreaming,
  geoStatus,
  geoError,
  onSaveHousehold,
  onShareLocation,
  onClearLocation,
  onClose,
}: AdopterContextDrawerProps) {
  const household = context.household;
  const location = context.location;

  const [dwellingType, setDwellingType] = useState<DwellingType | ''>(
    household?.dwelling_type ?? '',
  );
  const [hasChildren, setHasChildren] = useState<boolean | null>(
    household?.has_children ?? null,
  );
  const [hasOtherPets, setHasOtherPets] = useState<boolean | null>(
    household?.has_other_pets ?? null,
  );
  const [dailyHours, setDailyHours] = useState<string>(
    household?.daily_hours_alone !== null &&
      household?.daily_hours_alone !== undefined
      ? String(household.daily_hours_alone)
      : '',
  );
  const [reference, setReference] = useState<string>(
    location?.neighborhood_or_city ?? '',
  );
  const [justSaved, setJustSaved] = useState(false);
  const [isSharing, setIsSharing] = useState(false);

  useEffect(() => {
    setDwellingType(household?.dwelling_type ?? '');
    setHasChildren(household?.has_children ?? null);
    setHasOtherPets(household?.has_other_pets ?? null);
    setDailyHours(
      household?.daily_hours_alone !== null &&
        household?.daily_hours_alone !== undefined
        ? String(household.daily_hours_alone)
        : '',
    );
  }, [
    household?.dwelling_type,
    household?.has_children,
    household?.has_other_pets,
    household?.daily_hours_alone,
  ]);

  useEffect(() => {
    setReference(location?.neighborhood_or_city ?? '');
  }, [location?.neighborhood_or_city]);

  useEffect(() => {
    if (!justSaved) {
      return;
    }
    const timeout = window.setTimeout(() => setJustSaved(false), 2600);
    return () => window.clearTimeout(timeout);
  }, [justSaved]);

  const parsedHours = dailyHours.trim() === '' ? null : Number(dailyHours);
  const hoursValid =
    parsedHours === null ||
    (Number.isInteger(parsedHours) && parsedHours >= 0 && parsedHours <= 24);

  const disabled = isSaving || isStreaming;

  const handleShare = async () => {
    setIsSharing(true);
    try {
      await onShareLocation(reference);
    } catch {
      // Geolocation and context-update errors are surfaced by the parent.
    } finally {
      setIsSharing(false);
    }
  };

  const handleClear = async () => {
    try {
      await onClearLocation();
    } catch {
      // Surfaced by the parent.
    }
  };

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!hoursValid || disabled) {
      return;
    }
    const next: HouseholdProfile = {
      dwelling_type: dwellingType === '' ? null : dwellingType,
      has_children: hasChildren,
      has_other_pets: hasOtherPets,
      daily_hours_alone: parsedHours,
    };
    try {
      await onSaveHousehold(next);
      setJustSaved(true);
    } catch {
      // Surfaced by the parent.
    }
  };

  const sharing = isSharing || geoStatus === 'requesting';

  return (
    <section className="flex h-full flex-col bg-white">
      <header className="flex items-start justify-between gap-3 border-b border-stone-200 px-5 py-4">
        <div>
          <h2 className="text-sm font-semibold tracking-tight text-stone-900">
            Contexto del adoptante
          </h2>
          <p className="mt-0.5 text-xs leading-relaxed text-stone-500">
            Ayudá al asistente a recomendarte mejor.
          </p>
        </div>
        {onClose ? (
          <button
            type="button"
            onClick={onClose}
            aria-label="Cerrar panel de contexto"
            className="rounded-lg p-1.5 text-stone-400 transition hover:bg-stone-100 hover:text-stone-700"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        ) : null}
      </header>

      <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5">
        <div className="rounded-2xl border border-emerald-100 bg-emerald-50/60 p-4">
          <div className="flex items-start gap-3">
            <div className="rounded-xl bg-white p-2 text-emerald-600 shadow-sm">
              <MapPin className="h-4 w-4" aria-hidden="true" />
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-stone-900">Ubicación</p>
              {location ? (
                <p className="mt-0.5 truncate text-xs text-emerald-800">
                  {describeLocation(location)}
                </p>
              ) : (
                <p className="mt-0.5 text-xs leading-relaxed text-stone-500">
                  Compartí tu GPS para encontrar centros de adopción cercanos.
                </p>
              )}
            </div>
          </div>

          <div className="mt-3">
            <label
              htmlFor="location-reference"
              className="text-xs font-medium text-stone-600"
            >
              Ciudad o barrio (opcional)
            </label>
            <input
              id="location-reference"
              type="text"
              value={reference}
              onChange={(event) => setReference(event.target.value)}
              disabled={disabled}
              placeholder="Ej. Palermo, CABA"
              maxLength={255}
              className="mt-1 w-full rounded-lg border border-stone-200 bg-white px-3 py-2 text-xs text-stone-800 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-100 disabled:cursor-not-allowed disabled:opacity-60"
            />
          </div>

          <div className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={handleShare}
              disabled={disabled || sharing}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-emerald-300"
            >
              {sharing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <LocateFixed className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {location ? 'Actualizar ubicación' : 'Compartir mi ubicación'}
            </button>

            {location ? (
              <button
                type="button"
                onClick={handleClear}
                disabled={disabled}
                className="inline-flex items-center gap-1.5 rounded-lg border border-stone-200 bg-white px-3 py-1.5 text-xs font-medium text-stone-600 transition hover:border-red-200 hover:text-red-700 disabled:cursor-not-allowed disabled:opacity-60"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                Quitar
              </button>
            ) : null}
          </div>

          {geoError ? (
            <p className="mt-2 text-[11px] leading-relaxed text-red-600">
              {geoError}
            </p>
          ) : null}
        </div>

        <form onSubmit={handleSave} className="space-y-4">
          <div className="flex items-center gap-2">
            <Home className="h-4 w-4 text-emerald-600" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-stone-900">Tu hogar</h3>
          </div>

          <div>
            <label
              htmlFor="dwelling-type"
              className="text-xs font-medium text-stone-600"
            >
              Tipo de vivienda
            </label>
            <select
              id="dwelling-type"
              value={dwellingType}
              onChange={(event) =>
                setDwellingType(event.target.value as DwellingType | '')
              }
              disabled={disabled}
              className="mt-1 w-full rounded-lg border border-stone-200 bg-white px-3 py-2 text-xs text-stone-800 outline-none transition focus:border-emerald-400 focus:ring-2 focus:ring-emerald-100 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <option value="">Sin definir</option>
              {DWELLING_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>

          <BooleanField
            label="¿Hay niños en casa?"
            value={hasChildren}
            onChange={setHasChildren}
            disabled={disabled}
          />

          <BooleanField
            label="¿Ya tenés otras mascotas?"
            value={hasOtherPets}
            onChange={setHasOtherPets}
            disabled={disabled}
          />

          <div>
            <label
              htmlFor="daily-hours"
              className="text-xs font-medium text-stone-600"
            >
              Horas diarias que la mascota estaría sola
            </label>
            <input
              id="daily-hours"
              type="number"
              min={0}
              max={24}
              step={1}
              inputMode="numeric"
              value={dailyHours}
              onChange={(event) => setDailyHours(event.target.value)}
              disabled={disabled}
              placeholder="Ej. 6"
              className={`mt-1 w-full rounded-lg border bg-white px-3 py-2 text-xs text-stone-800 outline-none transition focus:ring-2 disabled:cursor-not-allowed disabled:opacity-60 ${
                hoursValid
                  ? 'border-stone-200 focus:border-emerald-400 focus:ring-emerald-100'
                  : 'border-red-300 focus:border-red-400 focus:ring-red-100'
              }`}
            />
            {!hoursValid ? (
              <p className="mt-1 text-[11px] text-red-600">
                Ingresá un número entero entre 0 y 24.
              </p>
            ) : null}
          </div>

          <button
            type="submit"
            disabled={disabled || !hoursValid}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-stone-300"
          >
            {isSaving ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : justSaved ? (
              <Check className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Save className="h-4 w-4" aria-hidden="true" />
            )}
            {justSaved ? 'Perfil guardado' : 'Guardar perfil del hogar'}
          </button>

          <p className="text-[11px] leading-relaxed text-stone-400">
            Estos datos se guardan en la conversación y se usan para recomendar
            mascotas compatibles con tu estilo de vida.
          </p>
        </form>
      </div>
    </section>
  );
}
