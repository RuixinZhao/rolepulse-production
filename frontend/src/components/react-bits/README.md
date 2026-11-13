# React Bits adaptations

The RolePulse public landing page follows the composition of <https://reactbits.dev/> and its source in `src/components/landingnew/`: a generous editorial introduction, a full-width interactive product stage, a contracting floating navigation bar, and an asymmetric feature gallery. The implementation uses RolePulse's blue/white palette and real graph/evidence APIs; reference-site branding, decorative backgrounds, and example business metrics are not included.

Adapted upstream components:

- `SpotlightCard.vue`: pointer-following light and keyboard-focus treatment, from [SpotlightCard](https://github.com/DavidHDev/react-bits/tree/main/src/content/Components/SpotlightCard).
- `AnimatedContent.vue`: Vue lifecycle port of the GSAP/ScrollTrigger entrance in [AnimatedContent](https://github.com/DavidHDev/react-bits/tree/main/src/content/Animations/AnimatedContent). Retains vertical translation, opacity, optional blur, delay/stagger, mount/scroll triggers, context cleanup and reduced-motion handling. Uses a shorter 24px movement and the gallery's restrained timing rather than a large decorative entrance.

Source revision reviewed: `4dc7b5b7772e1217c8fb8d2a7aa074302180e5b4` (local checkout), alongside the live reference site. Upstream license: MIT + Commons Clause; see `LICENSE.md`.

`useLandingMotion.ts` adds landing-only Lenis wheel interpolation (lerp 0.095, native touch), navigation section tracking and smooth anchor scrolling. Authentication uses normal browser scrolling. Listeners, observers and animation contexts are disposed when leaving the page. Both the entrance effects and wheel interpolation respond to changes in `prefers-reduced-motion`; the graph pauses its ongoing effects while offscreen or while the document is hidden.

Evidence selection uses a sliding shared highlight and a brief content transition, supports arrow/Home/End keys, and does not rotate automatically. Public/login navigation shares a short fade and translation. Reduced motion removes these transitions. Business navigation, login, registration, graph search and evidence fetching continue to use the existing Vue Router, Pinia and API modules.

Typography uses the shared `--font-sans` system sans-serif stack (SF/Segoe UI with PingFang/Microsoft YaHei for Chinese). Landing and authentication body copy is 15–17px, supporting labels are at least 12px apart from compact graph metadata, and body/supporting colors use `#475569` / `#52647b` for clearer contrast. Form inputs remain 16px on mobile. Canvas graph labels share the same font stack and are distributed around the graph to accommodate larger text.

The page canvas uses a restrained mist-blue palette (`#eff4fa`, `#f5f7fb`, `#eef3f8`) with a soft static blue wash near the top. White content cards and pale blue inset previews establish depth. All tinting lives in CSS backgrounds, below the text; supporting text uses the darker `#52647b` to preserve contrast on the tinted canvas. Authentication shares the same canvas and white form surface.

Validation covers desktop and 320/390px layouts, real API rendering, graph search/reset, evidence keyboard selection, homepage/login round trips, reduced motion, and the existing authentication/role end-to-end suite. Production preview remains the Docker frontend on port 5173, connected to the backend on port 5172.
