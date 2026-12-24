# Browser Broadcast Appliance - Windows x64 engineering test package

**Scope:** local WebM source, native CEF 158 callback capture, bounded live VP8/Opus encoding, and optional use of the existing V6.3 read-only viewer. This is not the completed interactive web browser with address bar, camera, or arbitrary webpage support. The first burn-in uses the included 5-minute original diagnostic fixture. For longer tests select an authorized, finite local WebM with audible stereo audio, 12 seconds to one hour. The launcher deliberately refuses to proceed without a passing hosted Windows smoke gate.

1. Extract the entire package, keeping the runtime folder together. This research build is unsigned; verify its provenance from the exact repository workflow before running. It is not intended for public release or arbitrary internet sites.
2. Requirements: Windows x64, Python 3, FFmpeg and ffprobe on PATH, and your separate extracted V6.3 package. No V6.3 files are changed or distributed here.
3. Double-click Start Burn-In.bat, enter the full path to the V6.3 folder, then choose the host's private LAN IPv4 address for viewers or leave blank for a local test. Do not forward the viewer port on a router or expose it to the internet. For a trusted LAN, the OS may prompt to permit inbound private-network access.
4. Leave the console open. The included test lasts about five minutes; viewers open the displayed address on port 8834. The source is selected explicitly, and the only listener that may be on the LAN is the read-only V6.3 viewer. Encoding handoff is on random loopback-only ports. The existing publisher remains independent.
5. Preserve the timestamped runs folder containing producer.log, encoder.log and report.json. Normal burn-in keeps compressed stream history in RAM; it does not record a large WebM file. Ctrl+C stops the trial. The independent short smoke test includes encoded output and marker report.

Windows uses the vendor CEF bootstrap executable and sandbox, not a disabled sandbox. The packaged runtime folder gets the required read/execute ACL for low-privilege app containers; no changes to network, browser profiles, or global firewall configuration are made by the launcher. The test uses a uniquely named temporary browser profile.

CEF build pinned to 158.0.7+g8900448+chromium-158.0.8127.108. See CEF-LICENSE.txt and CEF-CREDITS.html in the artifact. FFmpeg is an external requirement, not redistributed. The Linux live test passed; Windows must pass independently. A short fixture pass is not proof of long burn-in or group synchronization.
