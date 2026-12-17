import {
  EMPTY_LANDMARK,
  coordinatesInvalid,
  isLocated,
  landmarkLabel,
  landmarkOf,
  landmarkPoint,
  parseCoordinates,
  placeChoiceOf,
} from './place-search';

describe('parseCoordinates', () => {
  it.each([
    ['18.5204, 73.8567', 18.5204, 73.8567],
    ['18.5204 73.8567', 18.5204, 73.8567],
    ['  18.5204;73.8567 ', 18.5204, 73.8567],
    ['-33.86, 151.21', -33.86, 151.21],
  ])('reads %s as a latitude and longitude', (text, latitude, longitude) => {
    expect(parseCoordinates(text)).toEqual({ latitude, longitude });
  });

  it.each(['', '18.5204', '18.5, 73.8, 5', 'near the temple', '91, 10', '10, 181', 'a, b'])(
    'does not read "%s"',
    (text) => {
      expect(parseCoordinates(text)).toBeNull();
    },
  );
});

describe('a landmark', () => {
  it('is named the same way everywhere: place, then city, spaces tidied', () => {
    expect(landmarkLabel({ place: '  Kondhwa ', city: 'Pune', coordinates: '' })).toBe(
      'Kondhwa, Pune',
    );
    expect(landmarkLabel({ place: 'Pimpri   Chinchwad', city: '', coordinates: '' })).toBe(
      'Pimpri Chinchwad',
    );
    expect(landmarkLabel(EMPTY_LANDMARK)).toBe('');
  });

  it('becomes a point with just a name when no map position is given', () => {
    expect(landmarkPoint({ place: 'Kondhwa', city: 'Pune', coordinates: '' })).toEqual({
      label: 'Kondhwa, Pune',
    });
  });

  it('becomes a point with its position when one is pasted', () => {
    expect(landmarkPoint({ place: 'Kondhwa', city: '', coordinates: '18.4636, 73.8903' })).toEqual({
      latitude: 18.4636,
      longitude: 73.8903,
      label: 'Kondhwa',
    });
  });

  it('is no point until it has a name, or when its pasted position is not usable', () => {
    expect(landmarkPoint(EMPTY_LANDMARK)).toBeNull();
    expect(
      landmarkPoint({ place: 'Kondhwa', city: '', coordinates: 'near the temple' }),
    ).toBeNull();
    expect(coordinatesInvalid({ place: 'Kondhwa', city: '', coordinates: 'x' })).toBe(true);
    expect(coordinatesInvalid({ place: 'Kondhwa', city: '', coordinates: '  ' })).toBe(false);
  });

  it('is read back from a saved point, to change it', () => {
    expect(landmarkOf({ label: 'Kondhwa, Pune' })).toEqual({
      place: 'Kondhwa, Pune',
      city: '',
      coordinates: '',
    });
    expect(landmarkOf({ latitude: 18.5, longitude: 73.8, label: 'Pune godown' })).toEqual({
      place: 'Pune godown',
      city: '',
      coordinates: '18.5, 73.8',
    });
  });
});

describe('a point that may not be on the map', () => {
  it('is on the map only with both its latitude and longitude', () => {
    expect(isLocated({ latitude: 18.5, longitude: 73.8, label: 'A' })).toBe(true);
    expect(isLocated({ label: 'A' })).toBe(false);
    expect(isLocated({ latitude: null, longitude: null, label: 'A' })).toBe(false);
  });

  it('is not a search choice until it is on the map', () => {
    expect(placeChoiceOf({ label: 'Kondhwa, Pune' })).toBeNull();
    expect(placeChoiceOf({ latitude: 18.5, longitude: 73.8, label: 'Pune godown' })).toEqual({
      id: '18.5,73.8',
      label: 'Pune godown',
      latitude: 18.5,
      longitude: 73.8,
      pincode: null,
    });
  });
});
