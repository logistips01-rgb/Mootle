# Manual de redes de mootle

**Fuente de verdad del contenido social de mootle** (Instagram **@mootle_es**, 1 post/día).
Última actualización: **2026-12-13**.

> Versión visual (con 5 propuestas de post renderizadas sobre datos reales):
> https://claude.ai/artifact/PwKEJfvfCfH9dUHy2S2Sga

El diseño de mootle ya es sólido. Lo que falla es el **contenido**: comparar productos que
no son el mismo, títulos sucios, fotos con sellos. Este manual fija las reglas para que cada
post salga correcto.

---

## 1. Sistema de marca

| Token | Hex | Uso |
|---|---|---|
| Naranja mootle | `#e8590c` | Logo, precios, acentos, badges, marco y pie del post |
| Naranja oscuro | `#c2410c` | Kickers, CTA, enlaces |
| Tinta | `#16150f` | Texto y titulares |
| Crema | `#faf7f2` | Fondo de todos los posts |
| Verde ahorro | `#16a34a` | **Solo** descuentos y "−%" |
| Gris | `#7a736a` | Precio tachado, subtítulos |

- **Tipografía:** Inter Tight (titulares, 800) + Inter (texto/datos).
- **Logo:** siempre en minúscula; las **oo** son dos ruedas (no deformar; naranja/tinta/blanco según fondo).
- **Formato:** todo vertical/cuadrado de marca; mucho naranja (marco + pie en banda naranja); foto de producto grande.

## 2. Reglas de contenido (para "clavar" el post)

1. **El mismo producto exacto.** Comparar solo misma marca, modelo y color/variante. Si las fotos/variantes no cuadran, no es comparativa. *(Automatizado: `scraper/calidad.py` descarta lo que no es el mismo producto del grupo.)*
2. **Título limpio.** Marca + modelo + color. Nada de "Casco de moto modular…", SKUs ni mayúsculas de eBay.
3. **Precio con sentido y con fecha.** Dato verificable del día ("precios del 13 dic"). Descartar outliers; el tachado solo si el descuento es real.
4. **Atribución mootle — crítico.** eBay `customid=mootle`; TradeDoubler `a(3505826)`. **Nunca** guitle `a(3505824)`.
5. **Imagen limpia.** Producto sobre fondo claro, **sin sellos promocionales** ("Black Friday", "Early Bird", "SALE") ni marcas de agua. **Preferir la foto de catálogo de la tienda** (Máximo Moto, outletMOTARD, Albabike, Motocard) antes que la de eBay. Si solo hay foto "sucia", se descarta o se cambia de imagen.
6. **Un solo CTA:** mootle.es (el enlace clicable vive en la bio).

## 3. Tono

Framing **positivo** (aprendido de guitle, que evita antagonizar a las tiendas con las que nos
queremos afiliar):

- ✅ "mejor precio", "mínimo de hoy", "mínimo histórico", "bajada real".
- ⚠️ "chollo" y "bajada real" se **reservan para descuentos reales verificados** (no para cualquier post).
- ❌ Nunca "caro en X", "descuentos falsos", ni señalar a una tienda como la mala.
- En piezas de marca, no nombrar tiendas reales ("Tienda A, B, C").

## 4. Captions, hashtags y música

- **Estructura:** gancho en pregunta → dato con euros exactos (producto, precio, tiendas) → cifra de catálogo ("+10.900 productos en 5 tiendas") → CTA "mootle.es (link en la bio)" → hashtags → línea de música.
- **Hashtags:** máximo 7-8, cerrando siempre con `#mootle`.
  - Moto: `#motos #motosdeocasion #segundamano #moteros #comparador #mootle`
  - Equipación: `#equipacionmoto #cascos #guantesmoto #chaquetamoto #comparador #mootle`
- **Música:** siempre libre de derechos (Kevin MacLeod · incompetech.com · CC BY 4.0), mezclada en el vídeo y acreditada en el texto. Sin voces sintéticas: texto en pantalla. Todo 9:16.

## 5. Formatos por día (propuesta)

- Lun/Mié/Vie → **comparativa** de equipación (mismo producto, varias tiendas).
- Mar/Jue → **mejor precio / bajada real** (equipación o moto con bajada verificada).
- Sáb → **top** (varios productos).
- Dom → **multibuscador / marca** (notoriedad).

## 6. Método operativo (de guitle) — pendiente técnico

La clave de guitle es una **compuerta de revisión antes de publicar**, que hoy mootle no tiene:

1. **Preparar** (~11:00): generar el día entero sin publicar.
2. **Revisar** (~12:01): validar pieza a pieza (precio/stock reales, coherencia, imagen limpia) y aprobar. Solo se publica lo aprobado.
3. **Rehacer** lo que falle en el mismo turno (no depender de un recordatorio suelto).
4. **Control nocturno** de lo publicado + aviso a Manuel.

> Encargado a la sesión técnica (`Mootle-Técnica`). Ya en producción: emparejado + coherencia
> (`scraper/calidad.py`, 11 descartes correctos / 11.048, 0 falsos positivos). En curso:
> verificación precio/stock en vivo, regla de imagen y la compuerta en `scraper/social_daily.py`.
