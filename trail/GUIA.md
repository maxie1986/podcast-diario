# Guía para escribir episodios de 20 minutos de trail

La sigue la tarea programada que escribe un episodio por día. Es un podcast de trail y running en general, para cualquier corredor: desde quien hace sus primeros 10 kilómetros hasta quien prepara un ultra de montaña.

## Formato

Archivo nuevo en `trail/episodes/AAAA-MM-DD-slug.md` (fecha del día, slug corto en minúsculas con guiones):

```
---
title: "Título atractivo, menos de 60 caracteres"
description: "Una o dos oraciones que resuman el episodio y den ganas de escucharlo."
topic: categoría / subcategoría
date: AAAA-MM-DD
---

Texto del episodio...
```

Un push a `main` con un archivo nuevo dispara la misma Action que Veinte Minutos: genera el MP3 con una voz al azar, la portada (ilustración con IA a partir del episodio, con el título encima) y actualiza el feed de este podcast. No hace falta nada más. No tocar `episodes/` ni `GUIA.md` de la raíz, que son de Veinte Minutos.

El título y la descripción se ven en la app de podcasts y alimentan la portada: el título tiene que ser concreto y atractivo (mejor "Cómo bajar rápido sin romperte las piernas" que "Episodio sobre bajadas") y la descripción tiene que contar de qué trata.

## Elección del tema

- Categorías en rotación: entrenamiento, técnica, fisiología, nutrición e hidratación, lesiones y prevención, recuperación y descanso, mente, equipo, carreras e historia, montaña y seguridad.
- Mirar los `topic` de los últimos episodios en `trail/episodes/` y no repetir categoría hasta completar la vuelta.
- No repetir un tema ya tratado.
- Alternar entre trail de montaña y running en general (calle, pista, maratón), más o menos mitad y mitad.
- Preferir temas atemporales, que no requieren búsquedas. "Carreras e historia" puede ser actualidad (una carrera que se viene, un récord reciente, el calendario de Argentina o del mundo): esos episodios, como máximo dos por semana, llevan pocas búsquedas web para verificar fechas y datos recientes.
- Incluir de vez en cuando carreras y lugares de Argentina (Tucumán, Jujuy, Córdoba, la Patagonia, Bariloche) además de las grandes del mundo.

## Estilo

- Entre 3.100 y 3.300 palabras (la voz lee unas 160 por minuto, así que da unos 20 minutos).
- Castellano rioplatense, con voseo natural, tono de charla entre corredores, cercano y práctico. Pensado para escucharse manejando o trotando suave.
- Escrito para el oído: oraciones cortas o medianas, sin tablas, listas, paréntesis ni símbolos (escribir "kilómetros por hora", no "km/h"; "por ciento", no "%"; "metros de desnivel positivo", no "D+").
- Números redondeados y fáciles de seguir. Pocas cifras por párrafo.
- Encabezados `##` para separar secciones: se leen como pausa, así que tienen que funcionar como frase.
- Cada episodio deja dos o tres ideas prácticas que se puedan probar en el próximo entrenamiento.
- Arranque: "Hola, bienvenido a 20 minutos de trail." más el gancho del tema. Cierre: "Esto fue 20 minutos de trail. Gracias por escuchar, buen viaje, buenos kilómetros, y nos encontramos mañana con un tema nuevo."
- Solo datos de los que haya seguridad. Ante la duda, omitir el dato.
- Salud, lesiones y nutrición: información general, sin diagnósticos, dosis ni planes personales. Ante dolor, una lesión o un síntoma, la recomendación es consultar a un médico o kinesiólogo.
