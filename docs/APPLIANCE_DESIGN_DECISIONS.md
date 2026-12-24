# Browser Share Tool Appliance — confirmed product design decisions

Decision record: December 24, 2026. These are approved design requirements for the appliance; they do not certify implementation or test completion.

## Presenter Privacy

**Share your presentation. Not your computer.**

The appliance is designed to broadcast only the content explicitly selected within its dedicated browser. The host desktop, personal files not selected for presentation, other applications, operating-system notifications, browser chrome, file selection dialogs and broadcaster controls remain outside the intended broadcast.

**Desktop capture is intentionally excluded from the appliance.** This is a product feature, not a missing capability or a disclaimer. The presenter should be able to open, prepare and operate content without revealing the rest of the computing environment.

Use the heading **Presenter Privacy** and the wording above in the appliance user manual, brochure and introduction video after qualification.

Implementation and acceptance:
- Capture only the designated content renderer's picture and audio. Keep the application chrome, controls, source selection, file chooser and desktop outside the captured surface.
- Use explicit start/stop and source selection; retain visible active-broadcast status and ordinary camera/microphone permissions.
- Verify that unrelated applications, their audio and OS notifications do not enter the broadcast. Verify dialogs, menus, switching sources and full-screen viewer behavior.
- Privacy applies to content outside the selected source. The presenter remains responsible for sensitive information rendered by the selected page, video, document or camera.
- Do not offer a desktop capture mode or external browser capture in the appliance. The standalone V6.4 package remains a separate option with the established browser-choice workflow.

## Packaging and presenter workflow

- Flagship: one self-contained installation and launcher for the dedicated embedded browser, native capture, encoder/muxer, required Python runtime, LAN broadcaster and audience viewer; no external publisher-browser selection. Leave the user's existing browser environment alone.
- Side package: lightweight Browser Share Tool V6.4 retains supported publisher-browser selection and the existing capture workflow.
- Both packages are to share the LAN distribution and audience-sync foundation and be qualified separately before release.
- Appliance GUI: focused navigation, explicit broadcast start/stop, audience QR and status, camera/mic selection, shared-clock resync and compact technical controls. Include a native Open File dialog with a dropdown of validated supported media categories and extensions; default to supported types only. Test actual decoder/PDF support before advertising file types; an extension alone does not guarantee playback.
- Hardware concept: one laptop, our package and a Wi-Fi router; optional camera and microphone. No additional Internet infrastructure is required for local media.

This record documents product direction only. It does not merge the appliance branch into the production package or alter V6.3/V6.4 code.
