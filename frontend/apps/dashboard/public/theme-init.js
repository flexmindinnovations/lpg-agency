// Same stored choice the app's theme service reads, applied before first
// paint so the loader matches the theme (no light flash in dark mode).
try {
  const t = localStorage.getItem('lpg.theme');
  // 'system' leaves it to prefers-color-scheme; no stored choice defaults
  // to dark, as the theme service does.
  if (t !== 'system') {
    document.documentElement.setAttribute(
      'data-theme',
      t === 'light' || t === 'high-contrast' ? t : 'dark',
    );
  }
  // Preload the background image for the theme that is about to paint (dark has
  // its own file), so it is on first paint, not a late pop-in.
  const dark =
    t === 'system'
      ? window.matchMedia('(prefers-color-scheme: dark)').matches
      : !(t === 'light' || t === 'high-contrast');
  if (t !== 'high-contrast') {
    const l = document.createElement('link');
    l.rel = 'preload';
    l.as = 'image';
    l.href = dark ? '/textures/app-bg-dark.webp' : '/textures/app-bg-light.webp';
    document.head.appendChild(l);
  }
} catch {
  // Storage blocked: the app picks the theme once it starts.
}
