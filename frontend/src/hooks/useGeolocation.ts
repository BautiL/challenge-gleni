import { useCallback, useState } from 'react';

export type GeolocationStatus =
  | 'idle'
  | 'requesting'
  | 'success'
  | 'denied'
  | 'unavailable'
  | 'timeout'
  | 'error';

export interface BrowserPosition {
  latitude: number;
  longitude: number;
  accuracy: number;
}

export class GeolocationError extends Error {
  readonly reason: GeolocationStatus;

  constructor(reason: GeolocationStatus, message: string) {
    super(message);
    this.name = 'GeolocationError';
    this.reason = reason;
  }
}

function describeGeolocationError(
  error: GeolocationPositionError,
): GeolocationError {
  switch (error.code) {
    case error.PERMISSION_DENIED:
      return new GeolocationError(
        'denied',
        'Permiso de ubicación denegado. Podés habilitarlo en la configuración del navegador.',
      );
    case error.POSITION_UNAVAILABLE:
      return new GeolocationError(
        'unavailable',
        'Tu navegador no pudo obtener la ubicación. Verificá que el GPS esté disponible.',
      );
    case error.TIMEOUT:
      return new GeolocationError(
        'timeout',
        'La solicitud de ubicación tardó demasiado. Intentá de nuevo.',
      );
    default:
      return new GeolocationError(
        'error',
        'No se pudo obtener la ubicación del dispositivo.',
      );
  }
}

/**
 * Thin wrapper around ``navigator.geolocation.getCurrentPosition`` with
 * explicit handling for denied permission, unavailable position and timeout.
 */
export function useGeolocation() {
  const [status, setStatus] = useState<GeolocationStatus>('idle');
  const [position, setPosition] = useState<BrowserPosition | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const request = useCallback((): Promise<BrowserPosition> => {
    return new Promise<BrowserPosition>((resolve, reject) => {
      if (
        typeof navigator === 'undefined' ||
        !('geolocation' in navigator) ||
        navigator.geolocation === null
      ) {
        const unavailable = new GeolocationError(
          'unavailable',
          'Tu navegador no tiene soporte para geolocalización.',
        );
        setStatus('unavailable');
        setErrorMessage(unavailable.message);
        reject(unavailable);
        return;
      }

      setStatus('requesting');
      setErrorMessage(null);

      navigator.geolocation.getCurrentPosition(
        (browserPosition) => {
          const next: BrowserPosition = {
            latitude: browserPosition.coords.latitude,
            longitude: browserPosition.coords.longitude,
            accuracy: browserPosition.coords.accuracy,
          };
          setPosition(next);
          setStatus('success');
          setErrorMessage(null);
          resolve(next);
        },
        (browserError) => {
          const mapped = describeGeolocationError(browserError);
          setStatus(mapped.reason);
          setErrorMessage(mapped.message);
          reject(mapped);
        },
        {
          enableHighAccuracy: true,
          timeout: 12_000,
          maximumAge: 60_000,
        },
      );
    });
  }, []);

  return { status, position, errorMessage, request };
}
