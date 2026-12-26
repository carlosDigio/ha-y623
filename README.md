# Cámara Y623 para Home Assistant

Integración local para la YI Home 2K Pro (Y623) con
[y623-mainline](https://github.com/carlosDigio/y623-mainline) y su API `y623d`.
Sin nube ni MQTT: una consulta de estado por minuto, avisos de persona enviados
por la cámara y vídeo solo cuando se mira.

## Instalación

1. Copiar `custom_components/y623` a `config/custom_components/`. HACS (desde
   Home Assistant 2026.11, *Marketplace*) no admite repositorios privados; si este
   se hace público, se puede añadir como repositorio personalizado.
2. Reiniciar Home Assistant.
3. Ajustes → Dispositivos y servicios → Añadir → **Cámara Y623**. Pide la IP de
   la cámara, el puerto (8623), la clave de `secrets/y623d.token` y la URL
   `http://` de Home Assistant a la que la cámara puede llegar.
4. Opcional: importar los blueprints de `blueprints/automation/y623/`.

Las grabaciones están en **Multimedia → Grabaciones Y623**. Cada fragmento se
descarga de la cámara al reproducirlo (consume datos móviles).

## Modos

| Modo | Vídeo y audio | Grabación | Detector | Avisos |
|---|---|---|---|---|
| Privacidad | no | no | no | no |
| Normal | sí | según ajuste | no | no |
| Vigilancia | sí | según ajuste | sí | sí |
| Vigilancia silenciosa | sí | según ajuste | sí | no |

La privacidad solo sobrevive a un reinicio si la tarjeta tiene la grabación
activada (`ENABLE.REC`), porque los ajustes se guardan en esa partición.

## Seguridad

La API usa HTTP con una clave. Úsala solo en la red de casa o por WireGuard y
no abras el puerto en el router.

## Pruebas

Las pruebas arrancan un `y623d` real sobre una cámara simulada. Necesitan el
repositorio del firmware al lado (o `Y623_FIRMWARE`), un compilador de C,
`ffmpeg` y `pytest-homeassistant-custom-component`:

```sh
python -m pytest
```
