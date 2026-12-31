# Cámara Y623 para Home Assistant

[English](README.md) | **Español**

Integración local para la Yi 2K Pro (modelo Y623) con el firmware
[y623-mainline](https://github.com/carlosDigio/y623-mainline) de este fork y su
API `y623d`. No funciona con el firmware de fábrica ni con el proyecto original,
que no tiene esa API.

Sin nube ni MQTT: una consulta de estado por minuto, avisos de persona enviados
por la cámara y vídeo solo cuando se mira.

## Qué ofrece

- Vídeo principal y de baja calidad.
- Avisos de persona, con blueprints para notificar en el móvil con foto o avisar
  de un fallo de la cámara.
- Teléfonos conocidos: no avisa cuando llega alguien de casa.
- Modos, privacidad, micrófono, LED, visión nocturna, calidad, fps, corrección de
  lente y umbrales del detector.
- Estado de la cámara, el Wi-Fi, WireGuard, la memoria y la tarjeta SD.
- Grabaciones en el navegador de medios, con sonido.

## Instalación

1. Copia `custom_components/y623` a `config/custom_components/`. También puedes
   probar a añadir este repositorio como repositorio personalizado, de tipo
   integración, en HACS o Marketplace (sin probar).
2. Reinicia Home Assistant.
3. Ve a Ajustes → Dispositivos y servicios → Añadir → **Cámara Y623**. Pide la IP
   de la cámara, el puerto (8623), la clave (`secrets/y623d.token` al preparar la
   tarjeta) y la URL `http://` de Home Assistant a la que la cámara puede llegar.
4. Opcional: importa los blueprints de `blueprints/automation/y623/`.

Las grabaciones están en **Multimedia → Grabaciones Y623**. Cada fragmento se
descarga de la cámara al reproducirlo (consume datos móviles).

Probada con Home Assistant 2026.12.3.

## Modos

| Modo | Vídeo y audio | Grabación | Detector | Avisos |
|---|---|---|---|---|
| Privacidad | no | no | no | no |
| Normal | sí | según ajuste | no | no |
| Vigilancia | sí | según ajuste | sí | sí |
| Vigilancia silenciosa | sí | según ajuste | sí | no |

La privacidad solo sobrevive a un reinicio si la tarjeta tiene la grabación
activada (`ENABLE.REC`), porque los ajustes se guardan en esa partición.

## Teléfonos conocidos

Para no recibir avisos cuando llega alguien de casa: Ajustes → Dispositivos y
servicios → **Cámara Y623** → **Añadir teléfono**, con un nombre y la MAC (o la
IP) del teléfono en el Wi-Fi de la cámara. Hasta 10 teléfonos.

1. La cámara detecta a una persona y Home Assistant guarda una foto.
2. La cámara busca los teléfonos en su Wi-Fi. El router no interviene.
3. Si oye alguno, o lo oyó hace menos de 45 segundos, se registra en el evento
   «Persona conocida» con su nombre y no se avisa. Si no aparece ninguno en
   «Espera para reconocer teléfonos» (20 segundos), o la consulta falla, avisa.

- En el iPhone, la dirección Wi-Fi privada de esa red debe estar en **Fija**.
- Las grabaciones no cambian: se graba igual con un teléfono conocido.
- El router no puede tener activado el aislamiento de clientes Wi-Fi.
- Mientras haya un teléfono conocido, tampoco se avisa de otras personas. Una
  MAC se puede copiar: es un filtro de avisos, no un control de acceso.
- Requiere un firmware con `/api/phones`. Con uno anterior se avisa siempre.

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

## Licencia

0BSD, ver [LICENSE](LICENSE). Proyecto personal, sin soporte ni relación con YI.
