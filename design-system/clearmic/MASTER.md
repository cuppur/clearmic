# ClearMic 0.5 desktop design

## Product and user decisions

ClearMic is a native Windows microphone utility implemented in Python/Tk. The user selected the supplied reference layout, a new color palette, and motion/effects. Preserve that decision: brand header, horizontal meeting status and main action, a 57/43 mode-and-enrollment/listening split, and a full-width device/settings section. The earlier oversized marketing-style headline and vertically stacked enrollment treatment were rejected.

This is an operating audio tool. Device names, meters, model readiness and processing metrics must come from application state. Idle meters remain empty. Do not add decorative simulated waveforms or invented latency readings.

## Design guidance

UI UX Pro Max is installed at `C:/Users/cruelworld/.codex/skills/ui-ux-pro-max/` from `nextlevelbuilder/ui-ux-pro-max-skill`, revision `6ae86f61f520d6ca229d2f40e070410638c908c5`.

Verified local searches:

- `desktop productivity tool` / product: Productivity Tool; flat design and micro-interactions, clear hierarchy and functional colors.
- `Fluent 2 desktop controls` / style: Fluent 2; calm hierarchy, semantic tokens, subtle depth, platform-aware interaction, keyboard focus and reduced motion.
- `interrupted animation reduced motion` / UX: respect system motion preferences; keep motion purposeful and avoid animating every element.
- `dark text contrast` / UX: normal text contrast of at least 4.5:1.
- `keyboard focus visible` / UX: visible focus for interactive controls.

The generic audio design-system search returned a marketing landing-page pattern without a matched product. It was rejected. Native Tk is the existing stack; WinUI, web, or mobile implementation snippets are not treated as instructions to migrate it.

## Visual system

- Dark base: deep navy `#0C1424`; cards: blue slate `#1A2940`; status surface: `#122C49`.
- Primary accent: ice blue `#79C6FF`; primary text: `#EEF5FF`; secondary text: `#99ACC4`.
- The meeting action is the most prominent button. Listening uses a related cyan; stop/pause/warnings retain distinct semantic treatment and text labels.
- Body and actions use Microsoft YaHei UI for Chinese Windows rendering. Metrics use Consolas. Do not fetch fonts at runtime.
- Keep reference-aligned regions and restrained borders. Use one component radius and spacing family rather than adding unrelated decorative cards.
- Default outer size is 1040×760 logical pixels; minimum is 780×600. At narrow widths, supporting cards stack and content remains vertically scrollable.
- Important status, error and route text may wrap without truncating the explanation.

## Motion and state

- Button hover: approximately 140 ms ease-out color/edge transition; bounds remain stable.
- Meters follow measured levels, with a quick rise, slower fall and a short peak hold. Stop/reset clears the displayed level and peak.
- A restrained status/edge breath appears only for an active, visible audio session and stops on pause/hide.
- Respect Windows client-area animation preferences. With animation disabled, controls immediately reach their final state.
- Repeated interactions cancel or replace pending transitions; closing the application cancels all animation timers.
- Effects must not compromise capture/render throughput or create background animation work while the window is hidden in the tray.

## Verification

Check both themes, default and compact sizes, tab changes, settings disclosure, all processing choices, keyboard focus, meter reset, interrupted hover, reduced motion, hidden-window behavior and timer cleanup. Visual evidence and the latest acceptance result are recorded in `design-qa.md` and `artifacts/validation/`.
