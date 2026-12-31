from pathlib import Path
import subprocess
import time
from unittest.mock import patch

import pytest

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import (
    async_mock_service,
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.y623.api import Y623Error
from custom_components.y623.audio import extract_alaw
from custom_components.y623.const import CONF_HA_URL, CONF_WEBHOOK_ID, DOMAIN
from custom_components.y623.diagnostics import async_get_config_entry_diagnostics
from homeassistant.components import media_source
from homeassistant.components.camera import async_get_image, async_get_stream_source
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT, CONF_TOKEN
from homeassistant.exceptions import HomeAssistantError
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from .conftest import TOKEN

HA_URL = "http://192.168.1.2:8123"


async def setup_entry(hass: HomeAssistant, camera) -> MockConfigEntry:
    hass.config.language = "en"
    assert await async_setup_component(hass, "media_source", {})
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Garaje",
        unique_id="98:03:cf:00:00:01",
        data={
            CONF_HOST: "127.0.0.1",
            CONF_PORT: camera.port,
            CONF_TOKEN: TOKEN,
            CONF_HA_URL: HA_URL,
            CONF_WEBHOOK_ID: "abc123hook",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def entity(hass: HomeAssistant, platform: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"98:03:cf:00:00:01_{key}"
    )
    assert entity_id, f"{platform} {key}"
    return entity_id


def state(hass: HomeAssistant, platform: str, key: str) -> str:
    return hass.states.get(entity(hass, platform, key)).state


async def call(hass, platform, service, key, **data):
    await hass.services.async_call(
        platform, service, {"entity_id": entity(hass, platform, key), **data},
        blocking=True,
    )
    await hass.async_block_till_done()


async def test_config_flow(hass: HomeAssistant, camera) -> None:
    camera.start()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    user = {CONF_NAME: "Garaje", CONF_HOST: "127.0.0.1", CONF_PORT: camera.port,
            CONF_HA_URL: HA_URL, CONF_TOKEN: "x" * 32}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user)
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**user, CONF_PORT: 1, CONF_TOKEN: TOKEN}
    )
    assert result["errors"] == {"base": "cannot_connect"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**user, CONF_TOKEN: TOKEN}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "98:03:cf:00:00:01"
    assert result["data"][CONF_WEBHOOK_ID]


async def test_entities_and_controls(hass: HomeAssistant, camera) -> None:
    camera.start()
    entry = await setup_entry(hass, camera)
    assert f"on_url={HA_URL}/api/webhook/abc123hook?state=1" in camera.read(
        "tmp/y623/persond.ctl"
    )
    assert state(hass, "sensor", "health") == "ok"
    assert state(hass, "sensor", "segments") == "2"
    assert state(hass, "binary_sensor", "recording_active") == "on"
    assert state(hass, "binary_sensor", "alert") == "off"
    assert state(hass, "select", "mode") == "surveillance"

    await call(hass, "select", "select_option", "mode", option="silent")
    assert state(hass, "switch", "notify") == "off"
    await call(hass, "select", "select_option", "mode", option="privacy")
    assert (camera.root / "tmp/y623/privacy").exists()
    assert state(hass, "switch", "privacy") == "on"
    await call(hass, "select", "select_option", "mode", option="surveillance")
    assert not (camera.root / "tmp/y623/privacy").exists()

    await call(hass, "switch", "turn_off", "mic")
    await call(hass, "number", "set_value", "threshold", value=60)
    await call(hass, "number", "set_value", "fps", value=12)
    await call(hass, "number", "set_value", "mic_gain", value=24)
    await call(hass, "select", "select_option", "rec_mode", option="event")
    await call(hass, "select", "select_option", "night", option="night")
    ctl = camera.read("tmp/y623/ctl")
    assert "gain=24" in ctl
    assert "mic=0" in ctl and "fps=12" in ctl and "event=1" in ctl
    assert "threshold=60" in camera.read("tmp/y623/persond.ctl")
    assert camera.read("tmp/camrtsp.ctl") == "mode=night\n"
    assert state(hass, "switch", "lens_correction") == "off"
    await call(hass, "switch", "turn_on", "lens_correction")
    assert state(hass, "switch", "lens_correction") == "on"
    assert "-L f1100" in camera.read("tmp/y623/camrtsp.args")

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert TOKEN not in str(diagnostics) and "abc123hook" not in str(diagnostics)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_person_events(
    hass: HomeAssistant, camera, hass_client_no_auth, freezer: FrozenDateTimeFactory
) -> None:
    camera.start()
    await setup_entry(hass, camera)
    client = await hass_client_no_auth()

    async def push(value: int) -> None:
        await client.get(f"/api/webhook/abc123hook?state={value}")
        await hass.async_block_till_done()

    assert state(hass, "event", "person_alert") == "unknown"
    await push(1)
    assert state(hass, "binary_sensor", "person") == "on"
    first = state(hass, "event", "person_alert")
    assert first != "unknown"
    await push(0)
    assert state(hass, "binary_sensor", "person") == "off"

    freezer.tick(30)
    await push(1)  # inside the 60 s cooldown
    assert state(hass, "event", "person_alert") == first

    await call(hass, "button", "press", "silence_15")
    freezer.tick(120)
    await push(1)  # muted
    assert state(hass, "event", "person_alert") == first
    freezer.tick(15 * 60)
    await push(1)
    assert state(hass, "event", "person_alert") != first


@pytest.mark.parametrize("pushed", [False, True])
async def test_person_during_restart(
    hass: HomeAssistant, camera, hass_client_no_auth, pushed: bool
) -> None:
    """The alert waits until the automations that forward it are loaded."""
    if not pushed:
        camera.write("tmp/person.state", f"person=1\nperson_last={int(time.time()) - 60}\n")
    camera.start()
    hass.set_state(CoreState.starting)
    entry = await setup_entry(hass, camera)
    if pushed:
        client = await hass_client_no_auth()
        for _ in range(2):
            await client.get("/api/webhook/abc123hook?state=1")
        await hass.async_block_till_done()
    assert state(hass, "event", "person_alert") == "unknown"
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    first = state(hass, "event", "person_alert")
    assert first != "unknown"

    # a reload does not repeat it
    with patch(
        "custom_components.y623.coordinator.Y623Coordinator.async_notify_person"
    ) as notify:
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        notify.assert_not_called()


async def test_old_person_after_restart(hass: HomeAssistant, camera) -> None:
    camera.write("tmp/person.state", f"person=0\nperson_last={int(time.time()) - 900}\n")
    camera.start()
    await setup_entry(hass, camera)
    assert state(hass, "event", "person_alert") == "unknown"


async def test_offline_alert_and_usage(
    hass: HomeAssistant, camera, freezer: FrozenDateTimeFactory
) -> None:
    camera.start()
    entry = await setup_entry(hass, camera)

    async def poll(seconds: int = 61) -> None:
        freezer.tick(seconds)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)

    camera.counters(1000, 2000)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert entry.runtime_data.data["wg"]["rx"] == 1000
    assert entry.runtime_data.last_update_success

    camera.stop()
    await poll()
    assert state(hass, "switch", "mic") == "unavailable"
    assert state(hass, "binary_sensor", "alert") == "off"
    for _ in range(3):
        await poll()
    alert = hass.states.get(entity(hass, "binary_sensor", "alert"))
    assert alert.state == "on" and alert.attributes["problems"] == ["offline"]


async def test_recordings(hass: HomeAssistant, camera, hass_client) -> None:
    camera.start()
    entry = await setup_entry(hass, camera)
    root = await media_source.async_browse_media(hass, f"media-source://{DOMAIN}")
    assert [c.title for c in root.children] == ["Garaje"]
    folder = await media_source.async_browse_media(
        hass, f"media-source://{DOMAIN}/{entry.entry_id}"
    )
    assert len(folder.children) == 2 and "grabando" in folder.children[0].title
    media = await media_source.async_resolve_media(
        hass, folder.children[1].media_content_id, None
    )
    assert media.mime_type == "video/mp4"
    assert media.url.endswith(f"/{entry.entry_id}/R0000001.TS.mp4")
    client = await hass_client()
    bad = await client.get(f"/api/y623/recording/{entry.entry_id}/OTHER.TS.mp4")
    assert bad.status == 404

    # a real MPEG-TS segment comes back as a playable MP4
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180",
         "-t", "1", "-c:v", "libx264", "-f", "mpegts",
         str(camera.root / "record/Y623/R0000001.TS")],
        check=True,
    )
    response = await client.get(media.url)
    assert response.status == 200
    assert response.headers["Content-Type"] == "video/mp4"
    assert (await response.read())[4:8] == b"ftyp"


async def test_camera(
    hass: HomeAssistant, camera, freezer: FrozenDateTimeFactory
) -> None:
    camera.start()
    await setup_entry(hass, camera)
    entity_id = entity(hass, "camera", "camera_main")
    with patch(
        "homeassistant.components.ffmpeg.async_get_image", return_value=b"jpeg"
    ) as grab:
        assert (await async_get_image(hass, entity_id)).content == b"jpeg"
        await async_get_image(hass, entity_id)
        assert grab.call_count == 1  # cached to save mobile data
        freezer.tick(61)
        await async_get_image(hass, entity_id)
        assert grab.call_count == 2
        freezer.tick(1)
        hass.config_entries.async_entries("y623")[0].runtime_data.async_notify_person()
        await async_get_image(hass, entity_id)
        assert grab.call_count == 3  # an alert makes the cached still stale
    assert await async_get_stream_source(hass, entity_id) == "rtsp://127.0.0.1:554/main"
    await call(hass, "switch", "turn_on", "privacy")
    with pytest.raises(HomeAssistantError):  # HA refuses a camera that is off
        await async_get_stream_source(hass, entity_id)


async def test_missed_push_is_recovered_by_polling(hass: HomeAssistant, camera) -> None:
    camera.start()
    entry = await setup_entry(hass, camera)
    assert state(hass, "event", "person_alert") == "unknown"
    camera.write("tmp/person.state", "person=0\nperson_last=5000\n")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "event", "person_alert") != "unknown"


@pytest.mark.parametrize(
    ("name", "inputs"),
    [
        ("aviso_persona", {"evento": "event.a", "camara": "camera.a", "movil": "notify.a"}),
        ("aviso_alerta", {"alerta": "binary_sensor.a", "movil": "notify.a"}),
    ],
)
async def test_blueprints(hass: HomeAssistant, name, inputs) -> None:
    source = Path(__file__).parents[1] / f"blueprints/automation/y623/{name}.yaml"
    target = Path(hass.config.path(f"blueprints/automation/y623/{name}.yaml"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source.read_text())
    try:
        assert await async_setup_component(
            hass,
            "automation",
            {"automation": {"alias": name, "use_blueprint": {
                "path": f"y623/{name}.yaml", "input": inputs}}},
        )
        await hass.async_block_till_done()
        states = hass.states.async_all("automation")
        assert [s.state for s in states] == ["on"]
    finally:
        target.unlink()


async def test_person_blueprint_payload(hass: HomeAssistant) -> None:
    """Run the automation: loading alone does not catch undefined variables."""
    name = "aviso_persona"
    source = Path(__file__).parents[1] / f"blueprints/automation/y623/{name}.yaml"
    target = Path(hass.config.path(f"blueprints/automation/y623/{name}.yaml"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source.read_text())
    stills = async_mock_service(hass, "camera", "snapshot")
    sent = async_mock_service(hass, "notify", "phone")
    hass.states.async_set("event.a", "unknown")
    try:
        assert await async_setup_component(
            hass,
            "automation",
            {"automation": {"alias": name, "use_blueprint": {
                "path": f"y623/{name}.yaml",
                "input": {"evento": "event.a", "camara": "camera.a",
                          "movil": "notify.phone"}}}},
        )
        await hass.async_block_till_done()
        hass.states.async_set("event.a", "2026-12-27T20:00:00+00:00")
        await hass.async_block_till_done()
        assert stills[0].data["filename"] == "/media/y623_persona.jpg"
        data = sent[0].data["data"]
        assert data["url"] == "homeassistant://camera/?entityId=camera.a"
        assert data["clickAction"] == "/?more-info-entity-id=camera.a"
        assert sent[0].data["message"].endswith("] Persona detectada")
    finally:
        target.unlink()


def test_sound_is_aligned_to_the_video(tmp_path) -> None:
    def packet(pts: int, data: bytes) -> bytes:
        pes = b"\x00\x00\x01\xbd\x00" + bytes([len(data) + 8, 0x80, 0x80, 5]) + bytes([
            0x21 | (pts >> 29 & 14), pts >> 22 & 255, (pts >> 14 | 1) & 255,
            pts >> 7 & 255, (pts << 1 | 1) & 255,
        ]) + data
        pad = 184 - len(pes)
        stuffing = bytes([pad - 1, 0]) + b"\xff" * (pad - 2)
        return b"\x47\x41\x02\x30" + stuffing + pes

    source, target = tmp_path / "a.ts", tmp_path / "a.alaw"
    source.write_bytes(b"\x47\x00\x00\x10" + bytes(184))
    assert not extract_alaw(source, target) and not target.exists()
    # 20 ms at the start, then 20 ms one second later (microphone was off)
    source.write_bytes(packet(9000, b"a" * 160) + packet(99000, b"b" * 160))
    assert extract_alaw(source, target)
    assert target.read_bytes() == b"a" * 160 + b"\xd5" * 7840 + b"b" * 160


PHONE = "a2:11:22:33:44:55"


async def add_phone(hass, entry, name=" Carlos ", address="A2-11-22-33-44-55"):
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "phone"), context={"source": SOURCE_USER}
    )
    if result["type"] is not FlowResultType.FORM:
        return result
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_NAME: name, "address": address}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    return result


async def finish_check(hass, entry) -> None:
    await entry.runtime_data._phone_check
    await hass.async_block_till_done()


async def test_phone_list(hass: HomeAssistant, camera) -> None:
    camera.start()
    entry = await setup_entry(hass, camera)
    for bad in ("hello", "a2:11:22:33:44", "01:00:5e:00:00:01", "300.1.1.1", "0.0.0.0"):
        assert (await add_phone(hass, entry, address=bad))["errors"] == {
            "address": "invalid_address"
        }
    assert (await add_phone(hass, entry))["type"] is FlowResultType.CREATE_ENTRY
    assert (await add_phone(hass, entry, "Otro"))["errors"] == {"address": "duplicate"}
    await add_phone(hass, entry, "Ana", "192.168.0.30")
    coordinator = entry.runtime_data
    assert coordinator.phones == {PHONE: "Carlos", "192.168.0.30": "Ana"}
    assert coordinator.data["config"]["phones"] == f"{PHONE},192.168.0.30"
    assert f"phones={PHONE},192.168.0.30\n" in camera.read("tmp/y623/settings")
    assert hass.states.get("binary_sensor.carlos_connected").state == "off"
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert PHONE not in str(diagnostics)

    # change one, then remove both: the camera follows
    ana = next(s for s in entry.subentries.values() if s.title == "Ana")
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "phone"),
        context={"source": "reconfigure", "subentry_id": ana.subentry_id},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_NAME: "Ana", "address": "192.168.0.31"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.data["config"]["phones"] == f"{PHONE},192.168.0.31"
    for subentry_id in list(entry.subentries):
        hass.config_entries.async_remove_subentry(entry, subentry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.data["config"]["phones"] == ""
    assert hass.states.get("binary_sensor.carlos_connected") is None


async def test_known_phone_skips_the_alert(
    hass: HomeAssistant, camera, hass_client_no_auth
) -> None:
    camera.start()
    entry = await setup_entry(hass, camera)
    await add_phone(hass, entry)
    await call(hass, "number", "set_value", "phone_wait", value=5)
    client = await hass_client_no_auth()
    with patch(
        "homeassistant.components.ffmpeg.async_get_image", return_value=b"jpeg"
    ) as grab:
        # joins the Wi-Fi after the camera has seen its owner
        await client.get("/api/webhook/abc123hook?state=1")
        await hass.async_block_till_done()
        assert grab.call_count == 1  # picture taken at once
        assert state(hass, "event", "known_person") == "unknown"
        camera.write("tmp/arp.test", f"192.168.0.21 {PHONE}\n")
        await finish_check(hass, entry)
    known = hass.states.get(entity(hass, "event", "known_person"))
    assert known.attributes["phones"] == ["Carlos"]
    assert state(hass, "event", "person_alert") == "unknown"
    assert hass.states.get("binary_sensor.carlos_connected").state == "on"


async def test_unknown_person_alerts_after_the_wait(hass: HomeAssistant, camera) -> None:
    camera.start()
    entry = await setup_entry(hass, camera)
    await add_phone(hass, entry)
    camera.write("tmp/arp.test", "192.168.0.22 a2:00:00:00:00:99\n")  # a stranger's
    coordinator = entry.runtime_data
    coordinator.phone_wait_s = 3
    with patch(
        "homeassistant.components.ffmpeg.async_get_image", return_value=b"jpeg"
    ) as grab:
        coordinator.async_notify_person()
        coordinator.async_notify_person()  # one check at a time
        await hass.async_block_till_done()
        assert state(hass, "event", "person_alert") == "unknown"
        await finish_check(hass, entry)
        assert state(hass, "event", "person_alert") != "unknown"
        await async_get_image(hass, entity(hass, "camera", "camera_main"))
        assert grab.call_count == 1  # the alert carries the picture of the detection
    assert state(hass, "event", "known_person") == "unknown"


@pytest.mark.parametrize("failure", ["offline", "bad_answer"])
async def test_failed_check_alerts(hass: HomeAssistant, camera, failure) -> None:
    camera.start()
    entry = await setup_entry(hass, camera)
    await add_phone(hass, entry)
    coordinator = entry.runtime_data
    coordinator.phone_wait_s = 1
    if failure == "offline":
        camera.stop()
    with (
        patch("homeassistant.components.ffmpeg.async_get_image", return_value=None),
        patch.object(coordinator.api, "phones", return_value=[{}])
        if failure == "bad_answer"
        else patch.object(coordinator, "cooldown_s", 60),
    ):
        coordinator.async_notify_person()
        await finish_check(hass, entry)
    assert coordinator._last_notified


async def test_old_firmware_always_alerts(hass: HomeAssistant, camera) -> None:
    camera.start()
    entry = await setup_entry(hass, camera)
    await add_phone(hass, entry)
    camera.write("tmp/arp.test", f"192.168.0.21 {PHONE}\n")  # here, but not reported
    coordinator = entry.runtime_data
    coordinator.phone_wait_s = 0
    with (
        patch("homeassistant.components.ffmpeg.async_get_image", return_value=None),
        patch.object(coordinator.api, "phones", side_effect=Y623Error("http 404")),
    ):
        coordinator.async_notify_person()
        await finish_check(hass, entry)
    assert state(hass, "event", "person_alert") != "unknown"
    del coordinator.data["config"]["phones"]
    assert (await add_phone(hass, entry, "Ana"))["reason"] == "old_firmware"


async def test_reauth_and_reconfigure_reload(hass: HomeAssistant, camera) -> None:
    camera.start()
    entry = await setup_entry(hass, camera)
    before = entry.runtime_data
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: "127.0.0.1", CONF_PORT: camera.port, CONF_HA_URL: "http://10.0.0.1:8123"},
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data is not before
    assert entry.runtime_data.hook_url.startswith("http://10.0.0.1:8123")

    before = entry.runtime_data
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TOKEN: TOKEN}
    )
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data is not before
