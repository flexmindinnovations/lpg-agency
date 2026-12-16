import { HttpErrorResponse } from '@angular/common/http';
import { Observable, catchError, map, of, tap } from 'rxjs';
import {
  isAppError,
  toAppError,
  type DeliveryService,
  type GeoPointSchema,
} from '@lpg/shared/data-access';

/** A place picked from the search, or typed by hand. */
export interface PlaceChoice {
  readonly id: string;
  readonly label: string;
  readonly latitude: number;
  readonly longitude: number;
  readonly pincode: string | null;
}

/** What the search box needs before it asks the server. */
export const MIN_SEARCH_LENGTH = 3;

/** The server says no more searches today, or the map service is down. */
const SEARCH_BLOCKED_CODES = new Set(['PLACE_SEARCH_LIMIT_REACHED', 'PLACE_SEARCH_UNAVAILABLE']);

/** A place typed in by hand, when the map service cannot be asked. */
export interface TypedPlace {
  readonly label: string;
  readonly latitude: number | null;
  readonly longitude: number | null;
}

export const EMPTY_TYPED_PLACE: TypedPlace = { label: '', latitude: null, longitude: null };

/** The error's code, whether the HTTP pipeline already made an `AppError` of it or not. */
function appErrorCode(error: unknown): string | null {
  if (error instanceof HttpErrorResponse) return toAppError(error).errorCode;
  return isAppError(error) ? error.errorCode : null;
}

/** A place name from the map search is a whole address; a list wants its first part. */
export function firstPart(place: string): string {
  return place.split(',')[0]?.trim() ?? '';
}

/** A saved point as a search choice; null for a landmark not on the map yet. */
export function placeChoiceOf(point: GeoPointSchema): PlaceChoice | null {
  const { latitude, longitude } = point;
  if (
    latitude === null ||
    latitude === undefined ||
    longitude === null ||
    longitude === undefined
  ) {
    return null;
  }
  return {
    id: `${latitude},${longitude}`,
    label: point.label ?? '',
    latitude,
    longitude,
    pincode: null,
  };
}

/**
 * A Start or End typed as a landmark ("Kondhwa", "Pune") when place search
 * cannot be used. The map position is optional: pasted from a map, it lets the
 * route be checked against its customers at once; left out, the place can be
 * found on the map later from the route's details.
 */
export interface Landmark {
  readonly place: string;
  readonly city: string;
  readonly coordinates: string;
}

export const EMPTY_LANDMARK: Landmark = { place: '', city: '', coordinates: '' };

/** "18.5204, 73.8567" (as a map copies it), with a comma, space or semicolon between. */
export function parseCoordinates(
  text: string,
): { readonly latitude: number; readonly longitude: number } | null {
  const parts = text
    .trim()
    .split(/[\s,;]+/)
    .filter((part) => part !== '');
  if (parts.length !== 2) return null;
  const [latitude, longitude] = parts.map(Number) as [number, number];
  const valid =
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    Math.abs(latitude) <= 90 &&
    Math.abs(longitude) <= 180;
  return valid ? { latitude, longitude } : null;
}

/** The name every screen shows for a landmark: "Kondhwa, Pune", spaces tidied. */
export function landmarkLabel(landmark: Landmark): string {
  return [landmark.place, landmark.city]
    .map((part) => part.trim().replace(/\s+/g, ' '))
    .filter((part) => part !== '')
    .join(', ');
}

/** True when map position text was typed but is not a latitude and longitude. */
export function coordinatesInvalid(landmark: Landmark): boolean {
  const text = landmark.coordinates.trim();
  return text !== '' && parseCoordinates(text) === null;
}

/** The landmark as a route point; null until it has a name and a usable position (or none). */
export function landmarkPoint(landmark: Landmark): GeoPointSchema | null {
  const label = landmarkLabel(landmark);
  if (label === '' || coordinatesInvalid(landmark)) return null;
  const position = parseCoordinates(landmark.coordinates);
  return position === null ? { label } : { ...position, label };
}

/** A saved point as the landmark fields, to change it. */
export function landmarkOf(point: GeoPointSchema): Landmark {
  const { latitude, longitude } = point;
  const located = typeof latitude === 'number' && typeof longitude === 'number';
  return {
    place: point.label ?? '',
    city: '',
    coordinates: located ? `${latitude}, ${longitude}` : '',
  };
}

/** True when the point is on the map (has its latitude and longitude). */
export function isLocated(point: GeoPointSchema): boolean {
  return typeof point.latitude === 'number' && typeof point.longitude === 'number';
}

export function geoPointOf(place: PlaceChoice): GeoPointSchema {
  return { latitude: place.latitude, longitude: place.longitude, label: place.label };
}

/** A typed place as a map point; null until it has a name and a valid pin. */
export function typedPoint(typed: TypedPlace): GeoPointSchema | null {
  const { latitude, longitude, label } = typed;
  const valid =
    latitude !== null &&
    longitude !== null &&
    Math.abs(latitude) <= 90 &&
    Math.abs(longitude) <= 180 &&
    label.trim() !== '';
  return valid ? { latitude, longitude, label: label.trim() } : null;
}

export interface PlaceSearchHooks {
  /** The map provider's credit, to show next to the results. */
  /** Optional: a screen that shows the map provider's credit takes it here. */
  readonly onAttribution?: (text: string) => void;
  /** The search worked, so an earlier "unavailable" note is stale. */
  readonly onWorking: () => void;
  /** Searches are used up or the service is down: staff type the places in. */
  readonly onBlocked: (note: string) => void;
}

/** The search the start and end boxes share; under three letters asks nothing. */
export function placeSearchFor(
  delivery: DeliveryService,
  hooks: PlaceSearchHooks,
): (query: string) => Observable<readonly PlaceChoice[]> {
  return (query) => {
    if (query.trim().length < MIN_SEARCH_LENGTH) return of([]);
    return delivery.searchPlaces(query.trim()).pipe(
      tap((response) => {
        hooks.onWorking();
        if (response.attribution) hooks.onAttribution?.(response.attribution);
      }),
      map((response) =>
        response.items.map((item) => ({
          id: `${item.latitude},${item.longitude}`,
          label: item.label,
          latitude: item.latitude,
          longitude: item.longitude,
          pincode: item.pincode ?? null,
        })),
      ),
      catchError((error: unknown) => {
        const code = appErrorCode(error);
        if (code !== null && SEARCH_BLOCKED_CODES.has(code)) {
          hooks.onBlocked(
            code === 'PLACE_SEARCH_LIMIT_REACHED'
              ? "Today's place searches are used up. Type the start and end by hand."
              : 'Place search is not available right now. Type the start and end by hand.',
          );
        }
        return of([]);
      }),
    );
  };
}
