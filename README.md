# Y623 camera for Home Assistant

**English** | [Español](README.es.md)

Local integration for the Yi 2K Pro (model Y623) running the
[y623-mainline](https://github.com/carlosDigio/y623-mainline) firmware of this
fork and its `y623d` API. It does not work with the stock firmware, nor with the
original project, which has no such API.

No cloud and no MQTT: one status request per minute, person alerts pushed by the
camera, and video only while somebody is watching.

## Features

- Main and low quality video.
- Person alerts, with blueprints that send a phone notification with a picture or
  warn about a camera problem (their texts are in Spanish).
- Known phones: no alert when someone from home arrives.
- Modes, privacy, microphone, LED, night vision, quality, fps, lens correction and
  detector thresholds.
- Status of the camera, Wi-Fi, WireGuard, memory and SD card.
- Recordings in the media browser, with sound.

## Installation

1. Copy `custom_components/y623` to `config/custom_components/`. You can also try
   adding this repository as a custom repository of type integration in HACS or
   Marketplace (untested).
2. Restart Home Assistant.
3. Go to Settings → Devices & services → Add → **Cámara Y623**. It asks for the IP
   address of the camera, the port (8623), the key (`secrets/y623d.token` when the
   card was prepared) and an `http://` URL of Home Assistant the camera can reach.
4. Optional: import the blueprints in `blueprints/automation/y623/`.

Recordings are in the media browser. Each segment is downloaded from the camera
when it is played, which uses mobile data.

Tested with Home Assistant 2026.12.3.

## Modes

| Mode | Video and audio | Recording | Detector | Alerts |
|---|---|---|---|---|
| Privacy | no | no | no | no |
| Normal | yes | as configured | no | no |
| Surveillance | yes | as configured | yes | yes |
| Silent surveillance | yes | as configured | yes | no |

Privacy only survives a reboot if the card has recording enabled (`ENABLE.REC`),
because the settings are stored on that partition.

## Known phones

To skip alerts when someone from home arrives, open the integration and choose
**Add phone**, with a name and the MAC (or IP) address of the phone on the
camera's Wi-Fi. Up to 10 phones.

1. The camera detects a person and Home Assistant takes a picture.
2. The camera looks for the phones on its own Wi-Fi.
3. If one answers, or did so in the last 45 seconds, the "Known person" event is
   logged and no alert is sent. If none shows up within "Wait to recognize
   phones" (20 seconds), or the request fails, the alert is sent.

- On an iPhone, the private Wi-Fi address of that network must be **Fixed**.
- Recording does not change: known people are recorded too.
- The router must not isolate Wi-Fi clients.
- While a known phone is there, other people raise no alert either. A MAC can be
  copied: this filters alerts, it is not access control.
- Watches count too: leave them out if they may stay near the camera.

## Security

The API is plain HTTP with a key. Use it only on the home network or through
WireGuard, and do not forward the port on the router.

## Tests

The tests run a real `y623d` on a simulated camera. They need the firmware
repository next to this one (or `Y623_FIRMWARE`), a C compiler, `ffmpeg` and
`pytest-homeassistant-custom-component`:

```sh
python -m pytest
```

## License

0BSD, see [LICENSE](LICENSE). Personal project, not supported and not affiliated
with YI.
