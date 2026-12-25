# Browser LAN Broadcaster

> **Project archive — V6.4 is the final Browser Share Tool version (December 25, 2026).** No further development is planned for this project. Future development continues at **[The Screen Transporter](https://github.com/Jim-dc95811/The_ScreenTransporter)**. The [archive website](https://jim-dc95811.github.io/Browser-Share-Tool/#downloads) preserves the final V6.4 package links, documentation and historical engineering materials. The source on this main branch is the earlier V6 release, preserved below for reference.

**One PC. Many screens. Free & Open Source.**

Browser LAN Broadcaster (V6, formerly Remote Edge Server) captures a playing Microsoft Edge tab on Windows 11, transports its encoded WebM stream through a small Python server, and plays it in a browser on another computer. The same local-network approach supports reusable older PCs and portable presentations using a laptop and Wi-Fi router. V6 has been field-tested with Microsoft Edge; support for other publishing browsers is not yet validated.

Unlike a remote desktop connection, the receiver gets a buffered audio/video stream rather than an interactive desktop. Unlike OBS-based distribution, this method uses the browser's built-in encoder and needs no separate streaming application.

```mermaid
flowchart LR
    A[Online or local content] --> B[Edge tab on Windows 11]
    B --> C[WebM capture]
    C --> D[Python rolling buffer]
    D -->|LAN / HTTP 8824| E[Compatible viewer browser]
    E --> F[Audio and video]
```

## Original V6 quick start (historical)

1. Download the repository using **Code → Download ZIP** and extract all files into one folder on the Windows 11 machine or VM.
2. Install a supported 64-bit Python 3 release (3.12 or later recommended; code requires at least 3.9) if Python is not already installed. No pip packages are required.
3. Double-click **Start Recorder.bat** on Windows 11. The batch file checks that a usable Python interpreter can actually run, then starts the server and opens the local capture page.
4. In Edge, open the desired video in another tab. At `http://localhost:8823/`, click **Start capture**, select that Edge tab, and include its audio.
5. Open the viewer on Windows 10 using the actual server IPv4 address displayed by the recorder or console. Example: `http://192.168.2.104:8824/`.
6. Wait for the default ten-second playback buffer and click **Play with sound** if prompted.

Keep the publisher tab and Python console open. Closing a viewer does not stop the capture. To end the broadcast, use **Stop stream** on the publisher.

## Documentation

- [User manual (PDF)](docs/assets/Browser_LAN_Broadcaster_V6_User_Manual.pdf) — installation, viewing, QR joining and everyday operation.
- [Licensing and responsible use (PDF)](docs/assets/Browser_LAN_Broadcaster_V6_Licensing_and_Responsible_Use_Statement.pdf) — independent project and permitted use.

- [Theory of operation](docs/Theory-of-Operation.md) — architecture, signal flow, buffering and late joining.
- [Technical reference manual](docs/Technical-Reference.md) — software list, installation, configuration, API, diagnosis and validation.
- [Original automated test results](TEST%20RESULTS.txt) — offline V6 test scope.

The viewer needs a compatible browser only. OBS, MediaMTX and Python are not required on Windows 10; neither OBS nor MediaMTX is required on the server for this method.

The December 21 rebrand changes visible labels only; the transport engine and protocol remain unchanged. The initial V6 streaming implementation passed synthetic-media/HTTP tests and was subsequently reported working successfully in the project's Windows LAN installation. The updated launcher checks interpreter availability and minimum version; its Windows execution still needs a field check.

For Shield11's network architecture and separate RDP option, see [Windows 10 Refurbishing](https://github.com/Jim-dc95811/Windows10_Refurbishing).

Designed for an internal LAN. The viewer listener is read-only but does not authenticate viewers or use HTTPS. It neither replaces the existing LAN isolation nor implements remote control.

## License

[MIT](LICENSE).
