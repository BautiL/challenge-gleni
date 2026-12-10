import type { GeoLocation } from '../types/chat';

export function formatTime(isoDate: string): string {
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) {
    return '';
  }
  return date.toLocaleTimeString('es', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat('es').format(value);
}

export function describeLocation(location: GeoLocation | null): string {
  if (!location) {
    return 'Ubicación sin compartir';
  }
  if (
    location.neighborhood_or_city &&
    location.neighborhood_or_city.trim().length > 0
  ) {
    return location.neighborhood_or_city;
  }
  return `${location.latitude.toFixed(4)}, ${location.longitude.toFixed(4)}`;
}
