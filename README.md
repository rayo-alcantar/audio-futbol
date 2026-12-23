# AudioFútbol

Audiojuego de fútbol accesible para personas ciegas y con baja visión en Windows. Se ejecuta sin consola mediante salida directa por **NVDA** (`nvdaControllerClient` DLL), respaldo automático asíncrono por **Windows SAPI5**, ventana gráfica de alto contraste y audio espacial normalizado.

## Novedades de la versión 0.23.0

Los partidos entre equipos parejos son más disputados y hay menos penales. Puedes jugar con el esquema **4-3-1-2** y el estadio grita los goles de los dos equipos.

En el modo carrera puedes [poner en venta a tus jugadores](docs/carrera-dt-mundial.md#vender-jugadores). La Libertadores y la Sudamericana se arman con la tabla final de cada liga. Las carreras nuevas usan los planteles reales de 39 clubes que antes tenían jugadores generados.

Boca Juniors, Racing Club, Independiente y San Lorenzo tienen los planteles corregidos por no-te-va-gustar.

¿Ya creaste un torneo? Entra en **Nuevo juego → Mis torneos** para jugarlo. Si alguien te lo compartió, elige **Crear → Importar un aporte ZIP** y abre el archivo sin descomprimirlo.

Si actualizaste los jugadores de un equipo, inicia una competición nueva y acepta usar el plantel local. Puedes seguir jugando tus partidas anteriores con los jugadores que tenían al guardarlas.

Consulta [cómo crear equipos y torneos](#crear-equipos-y-torneos) y el [historial de cambios](CHANGELOG.md).

## Inicio rápido

### Opción 1: versión portable para Windows (recomendada para jugadores)

1. Descarga [AudioFutbol_Portable.zip para Windows](https://github.com/rayo-alcantar/audio-futbol/releases/latest/download/AudioFutbol_Portable.zip).
2. Extrae el contenido en una carpeta con permisos de escritura.
3. Ejecuta `AudioFutbol.exe`. El juego conserva tus partidas (`saves/`, `.sav`), tu configuración (`config.json`) y tu mapa de sonidos (`sonidos.txt`) entre actualizaciones.

### Tribunas variadas

En **Opciones → Audio → Ambiente de tribuna**, usa las flechas para pasar del ambiente clásico incluido a una selección de 1 a 12 paquetes. Empieza con uno si usas datos móviles. Cada paquete añade 23 pistas. El primero ocupa unos 49 MB y la colección completa, 622 MB. Cambiar la selección no inicia ninguna descarga.

En **Opciones → Actualizaciones → Revisar audios opcionales de cabina, frases y tribunas**, escucha el tamaño pendiente y confirma si deseas continuar. Si se interrumpe la conexión, vuelve a revisar. Se conservarán los paquetes completos y se volverá a descargar el que quedó a medias.

Los cánticos se reproducen en orden aleatorio desde el disco a partir del siguiente partido. No necesitan internet, voces ni música de menú. Ajusta su nivel con **Volumen del ambiente de tribuna**. Si faltan todas las pistas o no se pueden reproducir, escucharás el ambiente clásico. Reducir el número de paquetes conserva los demás en el disco. Para recuperar espacio, cierra el juego y mueve fuera de `tribunas` las carpetas numeradas que ya no quieras usar.

La colección procede del aporte original de r-althor en [La Sala, mensaje 645](https://qcsalon.net/es/forum32/topic150549p22). Puede haber cánticos parecidos o pequeños fragmentos de la pista contigua.

### Elegir los audios opcionales

Si vienes de una versión anterior, usa **Opciones → Actualizaciones → Buscar actualizaciones ahora**. Acepta la actualización del programa y espera a que se reinicie. El mismo ejecutable incorpora el actualizador nuevo. Se conservan las partidas, las preferencias y los audios ya instalados. Si actualizas manualmente, conserva tu archivo de configuración.

1. Si solo quieres el lector de pantalla, deja desactivadas las dos opciones en **Opciones → Partido y reglas**. Así empieza una instalación nueva. El público, los efectos, la música y el festejo de gol siguen disponibles.
2. Activa **Cabina de relator y analista** para las conversaciones o **Frases pregrabadas del relator** para los comentarios grabados. Puedes usar una, las dos o ninguna.
3. En **Opciones → Actualizaciones**, elige **Revisar audios opcionales de cabina, frases y tribunas**. También se revisan al buscar actualizaciones manualmente. La comprobación al iniciar solo busca versiones del programa.
4. Escucha el tamaño y confirma cada descarga que quieras. Si la omites, puedes volver después. Sin los modelos, la cabina activada usa el lector. Sin las grabaciones, las frases no suenan. Reinicia el juego tras instalar los paquetes.

Desactivar un paquete impide que se ofrezcan sus actualizaciones y conserva sus archivos. Si quieres recuperar espacio, cierra el juego y mueve fuera de la carpeta del juego `voces` (cabina), `audios_generados` (frases) o `tribunas` (ambientes variados). Conserva una copia si personalizaste los audios. No muevas `sonidos`.

Para instalar sin conexión en el equipo de juego, descarga [los paquetes de audio](https://github.com/rayo-alcantar/audio-futbol/releases/tag/audios) desde otra conexión y extrae el ZIP elegido junto al ejecutable. Conserva la carpeta que trae el ZIP y respalda antes cualquier personalización. Activa la opción correspondiente.

### Opción 2: ejecución desde código fuente (entorno Conda `futbol`)

Puedes [descargar el código fuente de la versión 0.23.0](https://github.com/rayo-alcantar/audio-futbol/archive/refs/tags/v0.23.0.zip). Los modelos de voz se distribuyen por separado. Descomprime el código y abre una terminal en la carpeta del proyecto.

```powershell
# Crear el entorno por primera vez
conda env create -f environment.yml
conda activate futbol

# Iniciar sin ventana de consola (recomendado)
pythonw jugar.pyw
```

Si ya creaste el entorno o prefieres usar `pip` en un entorno virtual propio:

```powershell
pip install -e ".[dev]"
pythonw -m audiofutbol
```

Para escuchar al relator y al analista con sus propias voces, instala Piper y descarga los dos modelos de voz en la carpeta `voces`. Los modelos no están en el repositorio por su tamaño:

```powershell
pip install -e ".[voces]"
python -m piper.download_voices --download-dir voces es_ES-davefx-medium es_ES-sharvard-medium
```

Sin Piper o sin los modelos, la cabina se lee con la voz de tu lector de pantalla.

También puedes iniciar desde terminal con `python -m audiofutbol`.

## Accesibilidad, voz y audio

- **Voz prioritaria con NVDA DLL**: detecta automáticamente `lib/nvdaControllerClient64.dll` o `lib/nvdaControllerClient32.dll` según la arquitectura de Python e incluye soporte opcional para línea Braille.
- **Respaldo automático con Windows SAPI5**: si NVDA no está abierto, la cadena de voz cambia sin bloquear la interfaz a `SAPI.SpVoice` asíncrono.
- **Ventana accesible sin consola**: muestra el título de pantalla, el motor TTS activo, el estado en vivo del partido, el último mensaje hablado y las opciones del menú en alto contraste.
- **Audio normalizado EBU R128 y curva perceptual**: los efectos (`sonidos/`), música (`musica/`) y temas (`temas/`) están normalizados entre `-16.5` y `-22.5 LUFS` para no saturar ni tapar la voz del lector de pantalla. Los controles de volumen usan una curva exponencial suave con deslizador maestro y pasos de 5 por ciento.
- **Guardado seguro y migración heredada**: todas las partidas se guardan en formato JSON versionado dentro de `saves/`. Si existen partidas `.sav` de versiones anteriores (`v0.2`–`v0.14`) en la carpeta raíz o en `saves/`, se detectan y migran automáticamente con un deserializador restringido.
- **Cabina de relator y analista con voces propias**: dos voces neuronales de Piper conversan antes, durante y después del partido sin necesidad de internet. Piper trabaja en un proceso aparte; si falla, la línea se lee con el lector de pantalla y el juego sigue. `Espacio` o `Escape` saltan la línea y `Control` la corta.
- **Frases pregrabadas del relator**: 118 audios en `audios_generados/` suenan en los goles (según cómo se marcan), tiros desviados, postes, atajadas, penales, tarjetas, el VAR y algunas situaciones graciosas. No cambian el resultado del partido y se pueden reemplazar por grabaciones propias.
- **Actualizador integrado vía GitHub Releases**: comprueba actualizaciones al iniciar (configurable) o bajo demanda en Opciones, lee el historial de novedades antes de confirmar, verifica el hash **SHA-256** del paquete y protege frente a *Zip-Slip* sin sobrescribir `saves/`, `.sav`, `config.json` ni `sonidos.txt`.

## Competiciones y personalización

| Competición | Participantes | Formato |
|---|---|---|
| Mundial | 8, 16, 32 o 48 selecciones (oficial o personalizado) | Fase de grupos (en 48 equipos pasan los 2 primeros y 8 mejores terceros), eliminatorias, tercer lugar y final |
| Liga de Naciones | 8, 16, 32 o 48 selecciones (oficial o personalizado) | Liga a una vuelta, eliminatorias a ida y vuelta (gol de visitante configurable) y final a partido único |
| Copa América | 16 selecciones (10 de Conmebol y 6 invitadas) o edición personalizada de 8 o 16 | 4 grupos de 4 a una vuelta, cuartos, semifinales, tercer lugar y final; sede opcional en México, Brasil o Argentina con estadio de la final a elegir |
| Eliminatoria Latinoamericana al Mundial | 16 selecciones de América (10 de Conmebol y 6 de Concacaf) | Todos contra todos a ida y vuelta (30 jornadas); los 8 primeros van al Mundial y el noveno juega un repechaje contra Jordania |
| Liga de Campeones de la UEFA | 36 clubes | Fase de liga de 8 fechas, play-off del 9 al 24, eliminatorias a ida y vuelta y final única en Madrid |
| Copa Libertadores | 32 clubes (con 4 clubes mexicanos o solo Sudamérica) | 8 grupos de 4, ida y vuelta sin tiempo extra ni gol de visitante, final única en Montevideo |
| Copa Sudamericana | 32 clubes (28 sudamericanos y 4 mexicanos) | 8 grupos de 4, ida y vuelta sin tiempo extra ni gol de visitante, final única en Asunción |
| Copa Interamericana | 64 clubes de toda América | 16 grupos de 4 sorteados en 4 bombos, dieciseisavos a ida y vuelta y final única en Miami |
| Liga MX | 18 clubes | 17 jornadas y liguilla de 8 equipos a ida y vuelta (desempata mejor posición hasta semifinales) |
| Premier League | 20 clubes | 38 jornadas a ida y vuelta sin playoffs; zonas europeas y descenso |
| LaLiga 2026-27 | 20 clubes | 38 jornadas a ida y vuelta, desempate final por enfrentamientos directos, zonas europeas y tres descensos |
| Liga 1 de Perú | 18 clubes | Apertura y Clausura (17 fechas cada uno con localías invertidas), tabla acumulada y playoffs por el título |
| Liga Profesional Argentina | 20 clubes | 38 jornadas a ida y vuelta sin playoffs; zonas de Libertadores, Sudamericana y dos descensos |
| División Profesional de Bolivia | 16 clubes | 30 jornadas a ida y vuelta sin playoffs; campeón el que suma más puntos |
| LigaPro de Ecuador | 16 clubes | Fase inicial de 30 fechas a ida y vuelta y fase final con los puntos arrastrados: hexagonal por el título (1 a 6), cuadrangular por el cupo a la Sudamericana (7 a 10) y hexagonal del descenso (11 a 16, bajan dos) |
| Brasileirão Série A 2026 | 20 clubes | 38 jornadas de ida y vuelta; campeón por puntos, zonas continentales y cuatro descensos |
| Brasileirão Série B 2026 | 20 clubes | 38 jornadas de ida y vuelta; dos ascensos directos, dos por repechaje y cuatro descensos |
| Copa de clubes personalizada | 8, 16, 32 o 64 clubes libres, con sede opcional en un país con liga | Primero eliges la sede y el estadio de la final, luego los clubes; grupos de 4 a una vuelta (3 partidos) y eliminatorias |
| Partido amistoso | 57 selecciones (48 del Mundial y 9 adicionales) | Partido único en formato amistoso o eliminatoria con tiempo extra y penales |
| Amistoso de clubes | Cualquier club del catálogo global | Partido único entre dos clubes en el estadio de uno, o en un estadio neutral de un país con liga, en formato amistoso o eliminatoria |

En las competiciones de clubes puedes activar **Personalizar participantes** antes de iniciar para intercambiar cualquier club conservando el formato del torneo. Para agregar equipos, selecciones o torneos nuevos, consulta la [Guía para colaboradores](COLABORAR.md).

En **Nuevo juego > Ligas europeas** puedes elegir LaLiga o Premier League. LaLiga genera su calendario y muestra las zonas base de las competiciones europeas en la tabla y en el resumen final.

Para jugar en Brasil, elige **Nuevo juego > Brasileirão** y selecciona la división. Las dos se guardan por separado y tienen plantillas de la base de datos para todos sus clubes, sin sincronización con los fichajes. El juego genera el calendario; no reproduce las fechas de la CBF ni cambia automáticamente los participantes de la temporada siguiente. Las reglas de cada formato se basan en los reglamentos de la CBF de [Série A](https://stcbfsiteprdimgbrs.blob.core.windows.net/img-site/cdn/REC_Brasileiro_SA_rie_A_2026_v15_12_2025_final_02692c1077.pdf) y [Série B](https://stcbfsiteprdimgbrs.blob.core.windows.net/img-site/cdn/REC_Brasileiro_Serie_B_2026_85d55b9f72.pdf).

## Modo carrera

En **Nuevo juego → Modo carrera**, elige cualquier club del catálogo por nombre, región o liga. Hay 160 divisiones de 91 países, además de las ligas de clubes válidas que tengas en el Creador. Brasil se elige desde el mismo catálogo y conserva sus competiciones de carrera.

- **Temporada:** juega o simula. En **Bitácoras** consulta figura, posesión, tiros, paradas, goles, asistencias, tarjetas, lesiones y cambios. Las tablas de las otras ligas se actualizan al cerrar cada año.
- **Gestión del club:** abre los filtros de fichajes, pon jugadores en venta, negocia, revisa la carga física o programa cambios por minuto y marcador. Pulsa **D** en los menús y lectores de carrera para escuchar el presupuesto disponible.
- **Oficina → Director técnico:** consulta los puntos y la reputación del DT, dimite o busca un nuevo puesto. Cuando cambias de club, el dinero y los jugadores se quedan en el club anterior.

El progreso se guarda tras cada avance o cambio confirmado. Retómalo desde **Partidas guardadas → Continuar: Carrera mundial de DT**. Consulta la [guía de la carrera mundial](docs/carrera-dt-mundial.md) para ver los pasos de prueba y cómo funcionan los plazos. Un guardado anterior de la carrera exclusiva de Brasil sigue visible si ya existía; no se ofrece esa modalidad al iniciar una partida nueva.

## Bitácora de partidos

En el menú principal, elige **Bitácora de partidos**. El juego anota solo cada partido que juegas o simulas en torneos y amistosos: figura del partido, goleadores, asistentes, mejor portero, árbitro, estado del césped y ánimo final. También muestra un ranking de los jugadores más valiosos de todos los torneos. Se guarda en `saves/bitacora_partidos.json`.

## Crear equipos y torneos

En el menú principal, elige **Crear**:

- **Equipo:** crea un club o una selección, o parte de un equipo existente para actualizar su plantel. Añade jugadores por puesto o importa un CSV. Puedes proponer un cupo en una competición existente sin modificarla.
- **Torneo:** elige liga, liguilla, grupos, eliminación directa o un formato oficial como plantilla. Ajusta las reglas que correspondan y selecciona participantes del catálogo o de tus planteles.
- **Probar y compartir:** juega con el equipo, juega o simula el torneo y luego exporta un ZIP a Descargas. Si quieres compartirlo por GitHub, el juego abre un formulario de incidencia para que adjuntes el ZIP y decidas si lo envías.

**Para jugar tu torneo**, elige **Nuevo juego → Mis torneos** o **Jugar y guardar el torneo** en el editor. Cuando termines una sesión, elige **Guardar y volver al menú**. Continúa en **Partidas guardadas**. Cada torneo tiene su propia partida, que conserva sus reglas y jugadores aunque cambies el borrador.

**Para actualizar un plantel**, elige **Crear → Equipo → Club o Selección nacional → Actualizar el plantel de un equipo del catálogo**. En **Editar plantel** puedes añadir jugadores por nombre o importar un CSV de toda una liga con la columna equipo. Revisa los requisitos del plantel. Al empezar una competición con ese equipo, acepta usar la plantilla local. En una carrera nueva se ofrecen los cambios de la división inicial. Las partidas ya iniciadas conservan sus plantillas.

**Para recibir un torneo**, importa el ZIP completo desde Crear. Puedes elegir un aporte reciente de Descargas, buscar el archivo o pegar su ruta. Copiar archivos sueltos a competiciones no registra un torneo.

Los borradores se guardan en cada edición confirmada. Las pruebas no modifican las partidas oficiales y los archivos compartidos se pueden reabrir en **Crear → Importar un aporte ZIP**. Consulta la [guía de aportes](COLABORAR.md#crea-y-comparte-un-aporte-desde-el-juego).

## Controles y atajos

### Atajos globales de accesibilidad

Disponibles en todas las pantallas del juego:

| Tecla | Acción |
|---|---|
| `Control` | Silenciar la voz al instante |
| `F2` | Repetir el último mensaje hablado |
| `,` (coma) | Leer el mensaje anterior del historial de voz |
| `.` (punto) | Leer el mensaje siguiente del historial de voz |
| `Shift + ,` | Saltar al primer mensaje guardado en el historial |
| `Shift + .` | Saltar al último mensaje guardado en el historial |

El historial no guarda las opciones al recorrer menús o el tablero táctico. Puedes repetir la opción enfocada con `F2`; al saltar al inicio o al final del historial solo se lee el mensaje.

### Navegación en menús y lectores

| Tecla | Acción |
|---|---|
| `Flecha arriba / abajo` | Moverse entre opciones o líneas |
| `Flecha izquierda / derecha` | Cambiar valores o activar ajustes en Opciones |
| `Inicio / Fin` | Ir al primer o último elemento |
| `RePág / AvPág` | Saltar de 10 en 10 elementos |
| `Letras (A-Z)` | Saltar por inicial en listas de más de 5 elementos |
| `Enter` | Confirmar o seleccionar |
| `Escape` | Volver atrás o abrir el menú de pausa en partido |
| `Retroceso` | Salir de un lector de líneas o tablas |

### Atajos durante un partido

| Contexto | Teclas |
|---|---|
| Ataque (atajos rápidos) | `Q` cambio de frente, `F` pase filtrado, `R` regate, `D` disparo, `B` conducir el balón |
| Defensa (atajos rápidos) | `1` presionar arriba, `2` defender en bloque, `3` salir a marcar, `4` preparar contraataque, `5` barrida, `6` falta táctica, `7` trampa del fuera de juego |
| Táctica y contexto | `X` abrir táctica en vivo (esquema, posiciones, cobradores, roles de jugadores, mentalidad, rendimiento y rival), `N` lector estructurado con estado del partido (marcador, esquemas, ánimo, clima, tensión y llegadas por banda) |
| Información en vivo | `M` marcador y global, `T` minuto, `P` posesión, lugar exacto del balón (media luna, círculo central, mitad del terreno), carril, portador y quién lo marca, `G` goles, `A` tarjetas, `E` tiros y tiros a puerta, `S` estadísticas |
| Gestión y ayuda | `C` pedir cambio al cuarto árbitro (se aplica en la siguiente detención; 5 cambios + 1 en tiempo extra), `L` alineación en campo, `H` hacer tiempo, `V` historial del VAR, `F1` ayuda de atajos |
| Árbitro, césped, ánimo y figura | `I` cómo es el árbitro y qué ha sancionado, `O` estado del césped y riesgo de lesiones, `U` ánimo de los dos equipos, `J` figura del partido hasta ahora |
| Cabina | `Espacio` o `Escape` saltan la línea del relator o del analista, `Control` corta la voz o la frase pregrabada que esté sonando |
| Resumen y recuento | `Espacio` salta a la siguiente sección (goles, jugadas, estadísticas), `Escape` cancela la narración |

En amistosos y torneos, abre **Preparación del partido → Cambios por situación**, o pulsa **X → Cambios por situación** en juego. Elige quién sale, quién entra, la condición y el minuto mínimo. Por ejemplo: «Si se lesiona este jugador, desde el inicio» o «si vamos perdiendo, desde el minuto 65». Puedes preparar hasta tres reglas por partido. Se aplican en una detención si se cumple la condición y queda cupo; si no hay un cambio programado viable por lesión, puedes hacerlo manualmente. Estos planes no se guardan para el siguiente partido, salvo los que configures en Gestión del club dentro de la carrera.

Cada partido tiene un árbitro con su carácter (tarjetero, normal o permisivo; poco cordial, normal o dialogante), un estado del césped que influye en lesiones, cansancio y pases, y un ánimo de cada equipo que cambia con el marcador y el reloj. Las faltas se cobran desde el lugar donde ocurrieron y, en los tiros libres cercanos, puedes poner un cocodrilo detrás de la barrera o disparar por abajo.

## Menú de Opciones

El menú de **Opciones** está organizado por categorías para facilitar la navegación con lector de pantalla:

| Categoría | Ajustes disponibles |
|---|---|
| Audio | Volumen maestro, interruptor general de música, volumen de música, volumen de efectos, volumen del ambiente de tribuna, volumen de reacciones del público (aplausos y abucheos) y volumen de la cabina, todos de 5 en 5 por ciento; igualar el volumen de todos los sonidos; y salida de audio del juego, para escuchar el partido por un dispositivo y el lector de pantalla por otro |
| Partido y reglas | Duración de cada jugada (2 minutos, 1 minuto o 30 segundos), VAR, aviso de tiros a puerta, gol de visitante en la Liga de Naciones, ceremonias previas y de premiación, posición detallada del balón, aviso de quién te marca, cabina de relator y analista y frases pregrabadas del relator |
| Voz y accesibilidad | Salida a línea Braille con NVDA y prueba de voz con estado de la DLL |
| Actualizaciones | Búsqueda manual en GitHub Releases con lector de cambios e interruptor de búsqueda automática al iniciar |
| Leer las reglas del juego | Lector interactivo con el reglamento completo y controles |

## Arquitectura del proyecto

El código sigue una arquitectura modular que separa el dominio puro de fútbol, el motor de infraestructura, los datos y la capa de presentación:

| Ruta | Responsabilidad |
|---|---|
| [src/audiofutbol/app.py](src/audiofutbol/app.py) | Raíz de composición, registro de errores sin consola y ciclo de vida |
| [src/audiofutbol/domain/](src/audiofutbol/domain/models.py) | Entidades (`Player`, `Team`, `MatchResult`), motor de partido (`match/`) y competiciones (`competitions/`), sin dependencias de Pygame ni del sistema operativo |
| [src/audiofutbol/engine/](src/audiofutbol/engine/paths.py) | Infraestructura: rutas (`paths.py`), configuración (`config.py`), audio (`audio.py`), ventana HUD (`window.py`), cadena TTS (`tts/`) y actualizador (`updater.py`) |
| [src/audiofutbol/data/](src/audiofutbol/data/save_manager.py) | Lectores de CSV/JSON (`csv_loader.py`, `competition_loader.py`, `club_pool.py`) y persistencia JSON segura (`save_manager.py`) |
| [src/audiofutbol/ui/](src/audiofutbol/ui/widgets.py) | Widgets accesibles (`AudioUI`: menú, lector, confirmación y recuento por secciones) y textos de reglas (`rules_text.py`) |
| [src/audiofutbol/scenes/](src/audiofutbol/scenes/base.py) | Máquina de escenas: menú principal, hubs de torneos, personalización, amistosos, partido, opciones y actualizador |
| `datos/` y `competiciones/` | Bases CSV de selecciones y clubes, estadios y calendarios/participantes en JSON |
| `sonidos/`, `musica/` y `temas/` | Recursos de audio normalizados y mapeados mediante `sonidos.txt` |
| `voces/` y `audios_generados/` | Modelos de voz de Piper para la cabina y frases pregrabadas del relator (texto en `datos/frases_relator.txt`) |
| `scripts/` y `tests/` | Scripts de compilación/limpieza/audio y suite automatizada con `pytest` |

## Desarrollo, pruebas y compilación

```powershell
conda activate futbol

# Ejecutar toda la suite automatizada
pytest -v

# Compilar ejecutable portable sin consola (.exe y .zip)
.\scripts\setup_and_build.ps1

# Limpiar artefactos de compilación sin tocar saves/ ni config.json
.\scripts\clean.ps1
```

Opciones de `.\scripts\setup_and_build.ps1`:

- `-UseVenv`: usa `.venv` local en lugar del entorno Conda `futbol`.
- `-CleanAfter`: elimina `build/`, `dist/` y `AudioFutbol.spec` al finalizar.
- `-SkipTests`: omite `pytest` antes de compilar.

Si no usas la terminal, `COMPILAR.bat` compila con doble clic y deja `AudioFutbol_Portable.zip` en la carpeta del juego. `GENERAR_FRASES.bat` crea las frases del relator que falten a partir de `datos/frases_relator.txt`.

El script intenta instalar el motor Piper. El portable excluye los modelos y las frases incluso si están en el equipo de compilación. Consulta [cómo preparar los paquetes](docs/audios-opcionales.md).

También puedes compilar directamente con `python scripts/build_exe.py` dentro del entorno activo. Para reglas detalladas de contribución en código consulta [AGENTS.md](AGENTS.md), y para el historial de versiones revisa [CHANGELOG.md](CHANGELOG.md).

## Licencias de terceros

Las DLL del cliente controlador de NVDA incluidas en `lib/` se distribuyen bajo la licencia oficial de NVDA en [lib/LICENCIA_NVDA_controllerClient.txt](lib/LICENCIA_NVDA_controllerClient.txt).

Las voces de la cabina usan [Piper](https://github.com/OHF-Voice/piper1-gpl). El relator usa `es_ES-davefx-medium` (datos CC0) y el analista usa `es_ES-sharvard-medium` (corpus Sharvard de la Universidad de Edimburgo, licencia Creative Commons Atribución 3.0). Los detalles están en [voces/LEEME.txt](voces/LEEME.txt).

## Créditos

Esta versión incluye el trabajo de Asuma-Sarutovi: cabina de relator y analista, frases pregrabadas, árbitro, césped, ánimo, bitácora de partidos, capitanes, Eliminatoria Latinoamericana, sedes de torneos, amistoso de clubes, roles de jugadores y tiros libres. Gracias también a quienes aportan plantillas y reportan errores en QCSalón.
