# 🎯 Job Radar

Radar de ofertas de empleo para perfiles **QA Funcional & Automation**.
Busca en Google Jobs y en la web, **puntúa qué tan afín es cada oferta a tu perfil** y
**verifica qué tan creíble es** antes de que pierdas tiempo (o datos) con una estafa.

> Proyecto de portafolio de **Sebastián Rengifo Medina** · QA Automation (Python · Selenium · Playwright · Jira/Xray · Postman · SQL)

## ¿Qué problema resuelve?

Buscar trabajo en 5 portales a la vez es repetitivo, y las ofertas falsas ("inversión inicial", "gana USD 1500 por semana") abundan. Job Radar automatiza la búsqueda y deja a la vista **por qué** una oferta sube o baja de puesto, para que cada decisión sea auditable.

## Arquitectura

```mermaid
flowchart LR
    A[Fuentes<br/>Google Jobs · Brave · Remotive · RemoteOK] --> B[Normalizar a Job]
    B --> C[Deduplicar<br/>misma vacante en N portales]
    C --> D[Afinidad 0-100<br/>título + skills + ubicación]
    D --> E[Verificar enlaces<br/>HTTP, en paralelo]
    E --> F[Veracidad 0-100<br/>heurísticas anti-estafa]
    F --> G[Ranking = afinidad × confianza]
    G --> H[HTML · CSV · JSON]
    G --> I[(SQLite: solo nuevas)]
```

## Por qué no se "scrapea Google" directamente

- Scrapear `google.com` viola sus términos y se bloquea rápido.
- La API clásica **Custom Search JSON de Google está cerrada a cuentas nuevas y se apaga el 1-ene-2027**.

Por eso cada fuente es un *plugin* (`jobradar/sources/`) y se usan alternativas legítimas:

| Fuente | Qué aporta | Llave |
|---|---|---|
| `google_jobs` | El panel de empleos de Google (vía SerpAPI) | `SERPAPI_KEY` |
| `brave` | Búsqueda web restringida a portales de empleo (`site:`) | `BRAVE_API_KEY` |
| `jooble` | Agregador con miles de portales (incluye ofertas de LinkedIn e Indeed) | `JOOBLE_API_KEY` (gratis, por solicitud) |
| `himalayas` | Empleo remoto con filtro por país | no |
| `remotive` | Feed público de QA remoto | no |
| `remoteok` | Feed público de remoto | no |

Los portales que exigen pago para postular (por ejemplo JobLeads) se **ocultan** automáticamente; la lista se amplía con `trust.blocked_domains` en `config.yaml`.

Agregar otra fuente = una clase con un método `search()` (ver `sources/remotive.py`, ~30 líneas).

## Inicio rápido

```bash
git clone <tu-repo> && cd job-radar
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m jobradar run --demo          # prueba sin red ni llaves
cp .env.example .env                   # luego pega tus llaves
python -m jobradar sources             # ¿qué fuentes están listas?
python -m jobradar run                 # búsqueda real
python -m jobradar run --only-new      # solo ofertas que no habías visto
```

El reporte queda en `output/ofertas_AAAA-MM-DD.html` (también `.csv` y `.json`).
Sin llaves igual funcionan `remotive` y `remoteok`.

## Enfoques por niveles

Una sola búsqueda puede cubrir varios perfiles, ordenados por prioridad. En `config.yaml`:

```yaml
focus:
  - id: qa            # nivel 1: el de mayor prioridad
    label: "QA y automatización"
    cv: "CV_QA"
    queries: ["QA automation", "analista de pruebas"]
    target_titles: [qa automation, analista de pruebas]
    skills: {python: 8, selenium: 8}
  - id: backend       # nivel 2
    ...
  - id: android       # nivel 3
    ...
```

- Cada oferta se puntúa contra **todos** los enfoques y se asigna al que mejor encaja (si empatan, gana el de número más bajo).
- El bloque `profile` guarda lo compartido (ubicaciones, inglés, remoto) y cada enfoque puede sobrescribirlo.
- El reporte agrupa las ofertas por nivel. Cada una muestra el **CV sugerido**, las habilidades tuyas que conviene **destacar**
  y los términos que la oferta menciona (`watch_terms`) y **no están en tu perfil**: úsalos en tu CV solo si de verdad los conoces.
- `python -m jobradar run --focus qa` busca solo ese nivel y ahorra cuota de las APIs.
- Un `config.yaml` sin bloque `focus` sigue funcionando como un único enfoque.

## Cómo se calcula cada puntaje

**Afinidad (0-100)** — `jobradar/scoring.py`, todo configurable en `config.yaml`

| Componente | Puntos |
|---|---|
| Título coincide con tus cargos objetivo | +40 (o +25 si es parecido) |
| Habilidades encontradas (Python 8, Selenium 8, Postman 5…) | hasta +45 |
| Ubicación aceptada (Colombia / remoto LATAM / worldwide) | +15 (−30 si está fuera de alcance) |
| Área ajena (ventas, call center…) | −60 |
| Cargo senior/lead, o pide más años de los que tienes | −15 / −20 |
| Inglés compatible con tu nivel (CEFR) | +8 |

**Filtros del perfil** (`config.yaml`): `remote_only` muestra solo ofertas 100 % remotas, y `english_level` /
`english_tolerance` ocultan las que *exigen* más inglés del que aceptas (A2 + 1 nivel = hasta B1). El nivel se
detecta por códigos CEFR («B2»), palabras («inglés avanzado», «basic English») o «bilingüe». Si el inglés es
«deseable» no cuenta como requisito, y los supuestos (oferta escrita en inglés sin indicar nivel) solo restan
puntos, nunca ocultan.

**Confianza (0-100)** — `jobradar/trust.py`. Cada penalización queda escrita en la oferta.

- Frases típicas de estafa (inversión inicial, pago por adelantado, kit de inicio…)
- Pago semanal en USD poco realista · contacto por Gmail/Hotmail · solo WhatsApp/Telegram
- Enlaces acortados (bit.ly), sin HTTPS, o dominios de riesgo (`.xyz`, `.top`…)
- Dominio desconocido, empresa sin nombre, enlace caído (404), publicación vieja
- Bonus: la misma vacante aparece en varias fuentes independientes

Ofertas con confianza < 50 se mueven a una sección **"Descartadas por sospechosas"** del reporte, con el motivo.

> ⚠️ Son heurísticas, no una garantía. Antes de postular: confirma la oferta en la web oficial de la empresa y **nunca pagues ni envíes documentos de identidad** en una primera etapa.

## Pruebas

```bash
pip install -r requirements-dev.txt
pytest -v
```

37 pruebas sin necesidad de internet: parsers de cada fuente con respuestas simuladas, reglas de scoring y de veracidad, deduplicación, almacenamiento SQLite, y un caso de seguridad (el reporte HTML escapa contenido malicioso y bloquea enlaces `javascript:`). CI en GitHub Actions sobre Python 3.10–3.12.

## Automatización diaria (opcional)

`.github/workflows/daily.yml` ejecuta la búsqueda de lunes a viernes y sube el reporte como artefacto. Guarda `SERPAPI_KEY` y `BRAVE_API_KEY` en *Settings → Secrets and variables → Actions*.

## Estructura

```
jobradar/
  sources/     # un plugin por fuente (Google Jobs, Brave, Remotive, RemoteOK)
  scoring.py   # afinidad con el perfil
  trust.py     # veracidad de la oferta
  pipeline.py  # recolectar → deduplicar → puntuar → verificar → ordenar
  report.py    # HTML / CSV / JSON
  storage.py   # SQLite para "solo nuevas"
config.yaml    # tu perfil, queries, pesos y umbrales
tests/         # pytest
examples/      # datos de demostración
```

## Ideas para seguir

- [ ] Verificar con **Playwright** que la página de la oferta siga activa y contenga el cargo (detecta "soft 404")
- [ ] Notificaciones por Telegram/correo con las nuevas ofertas ≥ 70
- [ ] Panel con Streamlit, y paginación de resultados de Google Jobs
- [ ] Consultar reputación de la empresa (dominio, antigüedad del sitio)

## Licencia

MIT. Respeta los términos de cada API y portal; este proyecto no hace scraping de sitios que lo prohíben.
