# Publicar y mantener los audios opcionales

El programa se distribuye en `AudioFutbol_Portable.zip`. Conserva ese nombre para que los actualizadores antiguos encuentren el ejecutable nuevo. La versión estable del juego debe seguir siendo la más reciente de GitHub. En la publicación independiente [audios](https://github.com/rayo-alcantar/audio-futbol/releases/tag/audios), marcada como preliminar para excluirla del canal estable, se mantienen los catálogos y paquetes con nombres fijos.

| Archivo | Contenido | Opción |
|---|---|---|
| audios-cabina.zip | Modelos Piper, configuración y créditos en voces | Cabina de relator y analista |
| audios-frases.zip | Grabaciones, índices y créditos en audios_generados | Frases pregrabadas del relator |
| audios.json | Versión, tamaño en bytes y SHA-256 de la cabina y las frases | Comprobación manual |
| audios-tribunas-01.zip a audios-tribunas-12.zip | 23 archivos OGG por paquete | Ambiente de tribuna |
| tribunas.json | Versión, tamaño y SHA-256 de los paquetes de tribuna y de cada pista | Comprobación manual |

## Preparar los recursos

Desde la raíz del proyecto, usa el entorno futbol con el paquete instalado en modo editable. Trabaja con una copia limpia de las grabaciones y los dos modelos autorizados. Comprueba los créditos antes de publicar. El generador incluye los archivos admitidos de esas carpetas, incluso grabaciones locales. Revisa el inventario del JSON.

```powershell
conda activate futbol
$env:PYTHONPATH = "src"
python scripts/package_audio.py salida-audios --cabina 1 --frases 1
```

Usa una carpeta de salida nueva. En la primera publicación ambos números son 1. Si cambian solo las frases, incrementa solo su número. Compara el manifiesto anterior con el generado y conserva los datos exactos del ZIP que seguirá en el servidor. Sube primero el ZIP modificado y reemplaza `audios.json` al final. No borres la publicación ni cambies la etiqueta. No se necesita otra compilación para reemplazar grabaciones o modelos compatibles. Cambiar los nombres que espera Piper, las categorías del juego o el esquema del catálogo puede requerir una versión del programa.

## Comprobaciones

1. Verifica que el enlace estable del juego siga apuntando al portable, y descarga los tres recursos desde la publicación pública. Compara tamaños y SHA-256 con el manifiesto.
2. En una instalación limpia, deja ambas opciones desactivadas. La revisión de audios no debe consultar la red. Activa solo una y cancela la primera oferta. Al repetir la revisión, descarga únicamente ese paquete.
3. Prueba la combinación inversa y luego las dos. El catálogo identifica versiones y el juego compara el contenido de cada archivo con su SHA-256. Esto permite reconocer instalaciones anteriores sin registro local, detectar archivos dañados y evitar repetir una descarga si solo cambió el número de versión.
4. Comprueba el rechazo de descargas parciales y ZIP inesperados. La instalación usa una carpeta temporal y respalda los archivos reemplazados en `respaldo-cabina-...` o `respaldo-frases-...`. Los archivos adicionales se conservan, incluidas grabaciones propias o retiradas del catálogo. Revisa los respaldos antes de liberar espacio. Prevé espacio para el ZIP y su contenido descomprimido.
5. Reinicia y prueba la cabina y las frases en un partido. Comprueba el ambiente al pulsar Control o saltar la presentación. Revisa también el caso sin internet. Una falla del catálogo no debe bloquear la actualización del programa.

## Preparar las tribunas variadas

La fuente es el primer ZIP, `tracks_mono.zip`, compartido por r-althor en el [mensaje 645 de La Sala](https://qcsalon.net/es/forum32/topic150549p22). Combina tomas mono y estéreo. La segunda mezcla añade retardo artificial y ocupa más espacio. Se conserva el audio original sin recodificar.

Con FFmpeg disponible y el entorno anterior activado, ejecuta el siguiente comando en una carpeta de trabajo que tenga el ZIP original.

```powershell
python scripts/package_crowds.py tracks_mono.zip salida-tribunas --version 1
```

El programa verifica el inventario, separa la primera pista de sonido de cada contenedor, descarta el video y los metadatos de origen y comprueba la decodificación completa. Los paquetes se guardan sin una segunda compresión. El primero contiene las pistas 1, 13, 25 y así sucesivamente. La numeración estable permite actualizar un grupo sin cambiar los demás.

Para distribuirlos, agrega los 12 ZIP a la publicación `audios` y comprueba sus tamaños y hashes antes de subir `tribunas.json`. No sustituyas `audios.json`, reservado para la cabina y las frases. En revisiones parciales conserva en el catálogo las entradas exactas de los grupos que no cambian. Verifica que la publicación del juego siga siendo la última versión estable.

El cliente admite exclusivamente las rutas previstas dentro de `tribunas/01` a `tribunas/12`. Comprueba el espacio libre, el tamaño y SHA-256 del ZIP, su inventario, las cabeceras Vorbis y los hashes individuales. El catálogo y los ZIP proceden de la misma publicación, por lo que se confía en los responsables del repositorio. Los hashes detectan alteraciones respecto del catálogo, pero no sustituyen una firma independiente.

Para instalar sin conexión, extrae los ZIP preparados junto al ejecutable empezando por el 01. El ZIP original de Drive necesita el procesamiento anterior. Prueba el primer paquete sin música, la rotación, la pausa del descanso, la tanda de penales, la recuperación ante un OGG dañado y la vuelta al menú. Las pistas ya descargadas funcionan sin red.
