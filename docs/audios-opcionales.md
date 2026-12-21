# Publicar y mantener los audios opcionales

El programa se distribuye en `AudioFutbol_Portable.zip`. Conserva ese nombre para que los actualizadores antiguos encuentren el ejecutable nuevo. La versión estable del juego debe seguir siendo la más reciente de GitHub. En la publicación independiente [audios](https://github.com/rayo-alcantar/audio-futbol/releases/tag/audios), marcada como preliminar para excluirla del canal estable, se mantienen tres archivos con nombres fijos.

| Archivo | Contenido | Opción |
|---|---|---|
| audios-cabina.zip | Modelos Piper, configuración y créditos en voces | Cabina de relator y analista |
| audios-frases.zip | Grabaciones, índices y créditos en audios_generados | Frases pregrabadas del relator |
| audios.json | Versión, tamaño en bytes y SHA-256 de cada paquete y de sus archivos | Comprobación manual |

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
