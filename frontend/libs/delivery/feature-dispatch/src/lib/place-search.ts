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

export function placeChoiceOf(point: GeoPointSchema): PlaceChoice {
  return {
    id: `${point.latitude},${point.longitude}`,
    label: point.label ?? '',
    latitude: point.latitude,
    longitude: point.longitude,
    pincode: null,
  };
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
  readonly onAttribution: (text: string) => void;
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
        if (response.attribution) hooks.onAttribution(response.attribution);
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
