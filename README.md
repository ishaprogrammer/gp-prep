# GP Prep Australia

Subject tree for doctors preparing for the RACGP Fellowship written exams (AKT & KFP).
Live at https://gp-prep.korevia.com.au

Stack: Python (FastAPI + Jinja2), HTML, CSS. Topic links don't do anything yet. Questions will be added topic by topic.

## Project layout

```
app/main.py              FastAPI app (routes: /, /api/subjects, /health)
app/templates/index.html Subject tree page
app/static/              CSS, JS, favicon
data/subjects.json       Subjects and their topics (edit this to change the tree)
deploy/                  systemd service + nginx config for the server
```

## Run locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8010
```

Open http://127.0.0.1:8010

## Deploy on the server (first time)

```bash
sudo git clone https://github.com/ishaprogrammer/gp-prep.git /var/www/gp-prep
cd /var/www/gp-prep
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
sudo chown -R www-data:www-data /var/www/gp-prep

sudo cp deploy/gp-prep.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now gp-prep

sudo cp deploy/nginx-gp-prep.conf /etc/nginx/sites-available/gp-prep
sudo ln -s /etc/nginx/sites-available/gp-prep /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx

# HTTPS
sudo certbot --nginx -d gp-prep.korevia.com.au
```

The DNS A record for `gp-prep.korevia.com.au` must point to the server IP.

## Update on the server

```bash
cd /var/www/gp-prep
sudo -u www-data git pull
sudo systemctl restart gp-prep
```

Changes to `data/subjects.json` show on the next page load without a restart.
