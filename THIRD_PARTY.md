# Third-party data and software

## Files that Unicorn ships (`static/vendor/`)

- **Bootstrap 5.3.3** (`bootstrap.min.css`, `bootstrap.bundle.min.js`). Copyright 2011-2024 The Bootstrap Authors. Licensed under the MIT licence (https://github.com/twbs/bootstrap/blob/main/LICENSE).
- **htmx 2** (`htmx.min.js`). Copyright Big Sky Software. Licensed under the Zero-Clause BSD licence (0BSD, https://github.com/bigskysoftware/htmx/blob/master/LICENSE).

## Letters (`static/fonts/`)

- **Fredoka**, for headings and figures. Copyright 2016 The Fredoka Project Authors (https://github.com/hafontia/Fredoka-One).
- **Atkinson Hyperlegible Next**, for the text. Copyright 2020-2024 The Atkinson Hyperlegible Next Project Authors (https://github.com/googlefonts/atkinson-hyperlegible-next). It was drawn for people who do not see well.

Both are under the SIL Open Font License 1.1; the licence is in `static/fonts/OFL.txt`. The files come from the site itself, never from a font service, so nobody learns who reads Unicorn.

## Data

- Postcode data © GeoNames, CC BY 4.0 (https://www.geonames.org/)

## Software the server runs

The Python packages Unicorn uses (Django, django-allauth, django-htmx, django-csp, django-environ, cryptography, PyYAML, numpy, scipy, gunicorn, mysqlclient and others) are open-source software under their own licences. They are listed with their versions in `requirements.txt`.
