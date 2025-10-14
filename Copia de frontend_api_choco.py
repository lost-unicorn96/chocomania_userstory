# ChocoMania - Aplicación web básica con FastAPI en un solo archivo
# Cumple: registro con política, login con bloqueo, reset con token, catálogo con filtros y paginación,
# pago simulado, seguimiento de pedidos, estado CI y frontend sencillo servido desde "/".
# Dependencias: fastapi, uvicorn (para ejecutar). No usa MongoDB ni librerías adicionales.

from __future__ import annotations
from typing import List, Optional, Dict, Any
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import time
import uuid
import re
import json

from fastapi import FastAPI, Request, Response, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

# ------------------------ Configuración básica ------------------------ #
APP_TITLE = "ChocoManía"
PORT = 8000
SESSION_COOKIE = "sid"

# Políticas y límites de seguridad
PASSWORD_POLICY = re.compile(r"^(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,}$")
LOGIN_MAX_ATTEMPTS = 3            # cantidad de intentos antes de bloquear
LOGIN_LOCK_MINUTES = 10           # minutos de bloqueo
SESSION_INACTIVITY_MIN = 30       # minutos de inactividad para expirar sesión
RESET_TOKEN_TTL_MINUTES = 20      # minutos de validez del token de reseteo

# ------------------------ Modelos en memoria (demo) ------------------------ #
@dataclass
class User:
    email: str
    pass_hash: str                 # hash simple para demo (base64), no usar en producción
    created_at: str
    failed_attempts: int = 0
    lock_until_ms: int = 0
    orders: List[str] = field(default_factory=list)

@dataclass
class Order:
    order_id: str
    email: str
    items: List[Dict[str, Any]]
    amount: int
    status: str
    timeline: List[Dict[str, Any]]

# Diccionarios de trabajo en memoria
users: Dict[str, User] = {}
sessions: Dict[str, Dict[str, Any]] = {}
reset_tokens: Dict[str, Dict[str, Any]] = {}
orders: Dict[str, Order] = {}

# ------------------------ Catálogo de productos ------------------------ #
categories = ["clásico", "vegano", "sin azúcar", "premium"]
products: List[Dict[str, Any]] = []
for i in range(1, 61):
    cat = categories[i % len(categories)]
    products.append(
        {
            "id": i,
            "name": f"Tableta {i} {cat}",
            "description": "Cacao 100% origen" if i % 5 == 0 else "Blend cacao 70%",
            "category": cat,
            "price": 2500 + (i % 7) * 250,
            "bestSellers": (60 - i) * 5 + (i * 17) % 500,
        }
    )

# ------------------------ Utilidades ------------------------ #
def now_iso() -> str:
    return datetime.utcnow().isoformat()

def simple_hash(s: str) -> str:
    # Hash muy básico para demo (base64). Reemplazar por bcrypt/argon2 en producción.
    import base64
    return base64.b64encode(s.encode("utf-8")).decode("utf-8")

def simple_check(s: str, h: str) -> bool:
    return simple_hash(s) == h

def strong_password(p: str) -> bool:
    return bool(PASSWORD_POLICY.match(p))

def get_session_email(request: Request) -> Optional[str]:
    sid = request.cookies.get(SESSION_COOKIE)
    if not sid:
        return None
    s = sessions.get(sid)
    if not s:
        return None
    # expira por inactividad
    if time.time() - s["last"] > SESSION_INACTIVITY_MIN * 60:
        sessions.pop(sid, None)
        return None
    s["last"] = time.time()
    return s["email"]

def require_auth(request: Request) -> str:
    email = get_session_email(request)
    if not email:
        raise HTTPException(401, "No autenticado")
    return email

# ------------------------ App ------------------------ #
app = FastAPI(title=APP_TITLE, version="1.0.0")

# ------------------------ Frontend (HTML en memoria) ------------------------ #
HTML = r"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>ChocoManía</title>
  <style>
    :root { font-family: Arial, Helvetica, sans-serif; }
    body { margin: 0; background: #faf4ef; color: #2b1e18; }
    header { background:#5a2d0c; color:#fff; padding:12px 16px; display:flex; justify-content:space-between; align-items:center; }
    nav a { color:#ffe8d2; margin:0 8px; text-decoration:none; font-weight:bold; }
    nav a.active { text-decoration:underline; }
    main { max-width:980px; margin:16px auto; padding:0 12px 32px; }
    .card { background:#fff; border-radius:12px; padding:14px; box-shadow:0 4px 16px rgba(0,0,0,.1); margin-bottom:12px; }
    .row { display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:12px; }
    input, select, button { padding:10px 12px; border-radius:10px; border:1px solid #d1bcae; }
    button { background:#7a4a36; color:#fff; border:none; cursor:pointer; }
    button.secondary { background:#d9c6bb; color:#2b1e18; }
    .pill { background:#ffe6d5; border-radius:999px; padding:2px 8px; font-size:12px; }
    .grid { display:grid; grid-template-columns:1fr auto; gap:10px; align-items:center; }
    .hidden { display:none; }
    .notice { background:#fff3cd; border:1px solid #ffeeba; color:#856404; padding:10px 12px; border-radius:10px; }
    .success { background:#d4edda; border:1px solid #c3e6cb; color:#155724; padding:10px 12px; border-radius:10px; }
    .pagination a { margin:0 6px; color:#7a4a36; text-decoration:none; }
    small.code { font-family:monospace; }
  </style>
</head>
<body>
  <header>
    <h1>ChocoManía</h1>
    <nav>
      <a href="#inicio" id="nav-inicio" class="active">Inicio</a>
      <a href="#catalogo" id="nav-catalogo">Catálogo</a>
      <a href="#carrito" id="nav-carrito">Carrito y Pago</a>
      <a href="#seguimiento" id="nav-seguimiento">Seguimiento</a>
      <a href="#perfil" id="nav-perfil">Mi perfil</a>
    </nav>
  </header>

  <main>
    <section id="inicio" class="card">
      <h2>Bienvenido</h2>
      <p>Chocolatería artesanal con tabletas, bombones y líneas <span class="pill">vegano</span> y <span class="pill">sin azúcar</span>.</p>
      <div class="row">
        <div class="card">
          <h3>Crear cuenta</h3>
          <form id="form-register">
            <input name="email" type="email" placeholder="Email" required>
            <input name="password" type="password" placeholder="Contraseña" required>
            <button>Registrarme</button>
          </form>
          <small>Política: mínimo 8, 1 mayúscula, 1 número y 1 símbolo.</small>
          <div id="reg-msg"></div>
        </div>
        <div class="card">
          <h3>Iniciar sesión</h3>
          <form id="form-login">
            <input name="email" type="email" placeholder="Email" required>
            <input name="password" type="password" placeholder="Contraseña" required>
            <button>Entrar</button>
          </form>
          <div id="login-msg"></div>
          <details style="margin-top:8px;">
            <summary>¿Olvidaste tu contraseña?</summary>
            <form id="form-reset-request" style="margin-top:8px;">
              <input name="email" type="email" placeholder="Tu email" required>
              <button class="secondary">Enviar enlace</button>
            </form>
            <div id="reset-msg"></div>
          </details>
        </div>
        <div class="card">
          <h3>Estado CI (simulado)</h3>
          <pre id="ci-status">{"branch":"main","pipeline":"green","coverage":0.72}</pre>
        </div>
      </div>
    </section>

    <section id="catalogo" class="card hidden">
      <h2>Catálogo</h2>
      <form id="filtros" class="grid">
        <div style="display:flex; gap:8px;">
          <select id="f-category">
            <option value="">Todas</option>
          </select>
          <input id="f-q" placeholder="Buscar...">
        </div>
        <div style="text-align:right;">
          <button>Aplicar</button>
          <button type="button" id="btn-clear" class="secondary">Limpiar</button>
        </div>
      </form>
      <div id="catalogo-list" class="row" style="margin-top:12px;"></div>
      <div id="catalogo-empty" class="notice hidden">No se encontraron resultados</div>
      <div id="paginacion" class="pagination" style="margin-top:12px;"></div>
    </section>

    <section id="carrito" class="card hidden">
      <h2>Carrito y Pago</h2>
      <div id="cart-items"></div>
      <p><strong>Total: $<span id="cart-total">0</span></strong></p>
      <h3>Pago</h3>
      <form id="form-pay" class="row">
        <div class="card">
          <label><input type="radio" name="method" value="webpay" checked> Webpay</label><br>
          <input name="cardNumber" placeholder="Tarjeta de prueba 4242424242424242">
        </div>
        <div class="card">
          <label><input type="radio" name="method" value="transferencia"> Transferencia</label><br>
          <small>Se confirmará automáticamente.</small>
        </div>
        <div style="align-self:center;">
          <button>Pagar</button>
        </div>
      </form>
      <div id="pay-msg"></div>
    </section>

    <section id="seguimiento" class="card hidden">
      <h2>Mis pedidos</h2>
      <div id="orders"></div>
    </section>

    <section id="perfil" class="card hidden">
      <h2>Mi perfil</h2>
      <p id="perfil-email">No autenticado.</p>
      <button id="btn-logout" class="secondary">Cerrar sesión</button>
      <h3>Restablecer contraseña con token</h3>
      <form id="form-reset-confirm" class="row">
        <input name="token" placeholder="Token">
        <input name="newPassword" type="password" placeholder="Nueva contraseña">
        <button>Actualizar</button>
      </form>
      <div id="reset-confirm-msg"></div>
    </section>
  </main>

  <script>
    // funciones auxiliares de fetch
    async function postJSON(url, data){ const r = await fetch(url, { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(data) }); return { ok:r.ok, data: await r.json() }; }
    async function getJSON(url){ const r = await fetch(url); return { ok:r.ok, data: await r.json() }; }

    // navegación básica
    const sections = ['inicio','catalogo','carrito','seguimiento','perfil'];
    function show(id){
      sections.forEach(s=>document.getElementById(s).classList.add('hidden'));
      document.getElementById(id).classList.remove('hidden');
      document.querySelectorAll('nav a').forEach(a=>a.classList.remove('active'));
      const nav = document.getElementById('nav-'+id); if(nav) nav.classList.add('active');
      if(id==='catalogo') loadCatalog();
      if(id==='seguimiento') loadOrders();
      if(id==='perfil') getJSON('/api/me').then(({data}) => { document.getElementById('perfil-email').textContent = data.email || 'No autenticado.'; });
    }
    window.addEventListener('hashchange',()=>show(location.hash.slice(1)||'inicio'));
    show(location.hash.slice(1)||'inicio');

    // estado CI fijo
    document.getElementById('ci-status').textContent = JSON.stringify({branch:'main', pipeline:'green', coverage:0.72}, null, 2);

    // registro
    document.getElementById('form-register').addEventListener('submit', async (e)=>{
      e.preventDefault();
      const data = Object.fromEntries(new FormData(e.target).entries());
      const r = await postJSON('/api/register', data);
      document.getElementById('reg-msg').innerHTML = r.ok ? "<div class='success'>Cuenta creada</div>" : "<div class='notice'>"+(r.data.error||'Error')+"</div>";
      if(r.ok){ document.getElementById('perfil-email').textContent = data.email; }
    });

    // login
    document.getElementById('form-login').addEventListener('submit', async (e)=>{
      e.preventDefault();
      const data = Object.fromEntries(new FormData(e.target).entries());
      const r = await postJSON('/api/login', data);
      document.getElementById('login-msg').innerHTML = r.ok ? "<div class='success'>Login exitoso</div>" : "<div class='notice'>"+(r.data.error||'Credenciales inválidas')+"</div>";
      if(r.ok){ document.getElementById('perfil-email').textContent = data.email; }
    });

    // logout
    document.getElementById('btn-logout').addEventListener('click', async ()=>{
      await fetch('/api/logout', { method:'POST' });
      document.getElementById('perfil-email').textContent = 'No autenticado.';
    });

    // solicitar reset
    document.getElementById('form-reset-request').addEventListener('submit', async (e)=>{
      e.preventDefault();
      const data = Object.fromEntries(new FormData(e.target).entries());
      const r = await postJSON('/api/password-reset', data);
      document.getElementById('reset-msg').innerHTML = "<div class='success'>"+(r.data.message||'Enlace enviado')+"</div>";
    });

    // confirmar reset
    document.getElementById('form-reset-confirm').addEventListener('submit', async (e)=>{
      e.preventDefault();
      const data = Object.fromEntries(new FormData(e.target).entries());
      const r = await postJSON('/api/password-reset/confirm', data);
      document.getElementById('reset-confirm-msg').innerHTML = r.ok ? "<div class='success'>"+r.data.message+"</div>" : "<div class='notice'>"+(r.data.error||'Error')+"</div>";
    });

    // catálogo
    const fCategory = document.getElementById('f-category');
    const fQ = document.getElementById('f-q');
    const listEl = document.getElementById('catalogo-list');
    const emptyEl = document.getElementById('catalogo-empty');
    const pagEl = document.getElementById('paginacion');
    ['clásico','vegano','sin azúcar','premium'].forEach(c=>{ const o=document.createElement('option'); o.value=c; o.textContent=c; fCategory.appendChild(o); });

    async function loadCatalog(page){
      const params = new URLSearchParams();
      if(fCategory.value) params.set('category', fCategory.value);
      if(fQ.value) params.set('q', fQ.value);
      params.set('page', page || '1');
      const {data} = await getJSON('/api/catalog?'+params.toString());
      const { items, total, page:pg, pageCount } = data;
      listEl.innerHTML='';
      items.forEach(p=>{
        const el = document.createElement('div'); el.className='card';
        el.innerHTML = `<div class='grid'>
          <div><h3>${p.name}</h3><div class='pill'>${p.category}</div><p>${p.description}</p><strong>$${p.price}</strong></div>
          <div><button data-id='${p.id}' class='btn-add'>Añadir</button></div>
        </div>`;
        listEl.appendChild(el);
      });
      emptyEl.classList.toggle('hidden', total !== 0);
      pagEl.innerHTML=''; for(let i=1;i<=pageCount;i++){ const a=document.createElement('a'); a.href='#catalogo'; a.textContent=i; if(i===pg){ a.style.fontWeight='700'; } a.addEventListener('click',ev=>{ev.preventDefault(); loadCatalog(i)}); pagEl.appendChild(a); }
      document.querySelectorAll('.btn-add').forEach(btn=>btn.addEventListener('click',()=>addToCart(parseInt(btn.dataset.id))));
    }
    document.getElementById('filtros').addEventListener('submit',e=>{ e.preventDefault(); loadCatalog(1); });
    document.getElementById('btn-clear').addEventListener('click',()=>{ fCategory.value=''; fQ.value=''; loadCatalog(1); });

    // carrito
    const cart = [];
    function addToCart(id){ const it = cart.find(x=>x.id===id); if(it) it.qty++; else cart.push({id, qty:1}); renderCart(); alert('Producto agregado'); }
    function renderCart(){ const cont=document.getElementById('cart-items'); cont.innerHTML=''; let total=0; cart.forEach(it=>{ const p=window.__CATALOG__?.find(pp=>pp.id===it.id) || null; const price = p ? p.price : 2500; total += price*it.qty; const row=document.createElement('div'); row.className='grid card'; row.innerHTML=`<div>Item #${it.id} × ${it.qty}</div>`; cont.appendChild(row); }); document.getElementById('cart-total').textContent = total; }
    window.__CATALOG__ = []; getJSON('/api/catalog?page=1').then(({data})=>{ window.__CATALOG__ = data.items; });

    // pago
    document.getElementById('form-pay').addEventListener('submit', async (e)=>{
      e.preventDefault();
      const data = Object.fromEntries(new FormData(e.target).entries());
      data.items = cart;
      const r = await postJSON('/api/pay', data);
      document.getElementById('pay-msg').innerHTML = r.ok ? "<div class='success'>Pago aprobado. Pedido "+r.data.orderId+"</div>" : "<div class='notice'>"+(r.data.error||'Pago rechazado')+"</div>";
      if(r.ok){ cart.length=0; renderCart(); }
    });

    // pedidos
    async function loadOrders(){
      const {ok, data} = await getJSON('/api/my-orders');
      const wrap = document.getElementById('orders'); wrap.innerHTML='';
      if(!ok){ wrap.innerHTML = '<div class="notice">Iniciar sesión para ver pedidos</div>'; return; }
      if(data.orders.length===0){ wrap.innerHTML = '<div class="notice">Aún no hay pedidos</div>'; return; }
      data.orders.forEach(o=>{
        const card = document.createElement('div'); card.className='card';
        card.innerHTML = `<h3>Pedido ${o.orderId}</h3>
          <p><strong>Estado:</strong> ${o.status} · <strong>Total:</strong> $${o.amount}</p>
          <ul>${o.timeline.map(t=>`<li>${new Date(t.at).toLocaleString()} → ${t.status}</li>`).join('')}</ul>`;
        wrap.appendChild(card);
      });
    }
  </script>
</body>
</html>
"""

# ------------------------ Rutas de frontend ------------------------ #
@app.get("/", response_class=HTMLResponse, tags=["frontend"])
def index():
    return HTML

# ------------------------ Endpoints de autenticación ------------------------ #
@app.post("/api/register", tags=["auth"])
def register(data: Dict[str, Any], response: Response):
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    if not email or not password:
        return JSONResponse({"error": "Email y contraseña requeridos"}, status_code=400)
    if email in users:
        return JSONResponse({"error": "El email ya está registrado"}, status_code=409)
    if not strong_password(password):
        return JSONResponse({"error": "La contraseña debe tener mínimo 8 caracteres, 1 mayúscula, 1 dígito y 1 símbolo"}, status_code=400)
    users[email] = User(email=email, pass_hash=simple_hash(password), created_at=now_iso())
    sid = str(uuid.uuid4())
    sessions[sid] = {"email": email, "last": time.time()}
    response.set_cookie(SESSION_COOKIE, sid, httponly=True)
    return {"ok": True, "message": "Cuenta creada", "email": email}

@app.post("/api/login", tags=["auth"])
def login(data: Dict[str, Any], response: Response):
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    u = users.get(email)
    if not u:
        return JSONResponse({"error": "Credenciales inválidas"}, status_code=401)
    now_ms = int(time.time() * 1000)
    if u.lock_until_ms and now_ms < u.lock_until_ms:
        return JSONResponse({"error": "Cuenta temporalmente bloqueada"}, status_code=423)
    if not simple_check(password, u.pass_hash):
        u.failed_attempts += 1
        if u.failed_attempts >= LOGIN_MAX_ATTEMPTS:
            u.lock_until_ms = now_ms + LOGIN_LOCK_MINUTES * 60 * 1000
            u.failed_attempts = 0
            return JSONResponse({"error": "Cuenta temporalmente bloqueada"}, status_code=423)
        return JSONResponse({"error": "Credenciales inválidas"}, status_code=401)
    u.failed_attempts = 0
    u.lock_until_ms = 0
    sid = str(uuid.uuid4())
    sessions[sid] = {"email": email, "last": time.time()}
    response.set_cookie(SESSION_COOKIE, sid, httponly=True)
    return {"ok": True, "message": "Login exitoso"}

@app.post("/api/logout", tags=["auth"])
def logout(request: Request, response: Response):
    sid = request.cookies.get(SESSION_COOKIE)
    if sid:
        sessions.pop(sid, None)
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}

@app.get("/api/me", tags=["auth"])
def me(request: Request):
    email = get_session_email(request)
    return {"email": email}

# ------------------------ Recuperación de contraseña ------------------------ #
@app.post("/api/password-reset", tags=["auth"])
def password_reset_request(data: Dict[str, Any], request: Request):
    email = str(data.get("email", "")).strip().lower()
    if email in users:
        token = str(uuid.uuid4())
        reset_tokens[token] = {"email": email, "expires": time.time() + RESET_TOKEN_TTL_MINUTES * 60, "used": False}
        link = f"{request.url.scheme}://{request.url.netloc}/#perfil?token={token}"
        return {"ok": True, "message": f"Enlace de reseteo: {link}"}
    return {"ok": True, "message": "Si el email existe, se enviará un enlace"}

@app.post("/api/password-reset/confirm", tags=["auth"])
def password_reset_confirm(data: Dict[str, Any]):
    token = str(data.get("token", ""))
    new_password = str(data.get("newPassword", ""))
    rec = reset_tokens.get(token)
    if not rec or rec["used"]:
        return JSONResponse({"error": "Token inválido"}, status_code=400)
    if time.time() > rec["expires"]:
        return JSONResponse({"error": "El token ha caducado, solicita uno nuevamente"}, status_code=400)
    if not strong_password(new_password):
        return JSONResponse({"error": "La contraseña no cumple la política"}, status_code=400)
    u = users.get(rec["email"])
    if not u:
        return JSONResponse({"error": "Usuario no existe"}, status_code=400)
    u.pass_hash = simple_hash(new_password)
    rec["used"] = True
    return {"ok": True, "message": "Contraseña actualizada"}

# ------------------------ Catálogo con filtros y paginación ------------------------ #
@app.get("/api/catalog", tags=["catalogo"])
def catalog(
    q: Optional[str] = Query(None, description="Texto de búsqueda"),
    category: Optional[str] = Query(None, description="Categoría"),
    page: int = Query(1, ge=1),
):
    page_size = 15
    results = sorted(products, key=lambda p: p["bestSellers"], reverse=True)
    if category:
        results = [p for p in results if p["category"] == category]
    if q:
        ql = q.lower()
        results = [p for p in results if ql in p["name"].lower() or ql in p["description"].lower()]
    total = len(results)
    start = (page - 1) * page_size
    items = results[start : start + page_size]
    return {
        "items": items,
        "total": total,
        "page": page,
        "pageSize": page_size,
        "pageCount": max(1, (total + page_size - 1) // page_size),
        "categories": categories,
    }

# ------------------------ Pago y pedidos ------------------------ #
@app.post("/api/pay", tags=["orders"])
def pay(request: Request, data: Dict[str, Any]):
    email = require_auth(request)
    items = data.get("items") or []
    method = data.get("method")
    card = str(data.get("cardNumber", "")).replace(" ", "")
    enriched = []
    amount = 0
    for it in items:
        pid = int(it.get("id"))
        qty = int(it.get("qty", 1))
        p = next((x for x in products if x["id"] == pid), None)
        price = p["price"] if p else 0
        enriched.append({"id": pid, "qty": qty, "name": p["name"] if p else None, "price": price})
        amount += price * qty
    approved = False
    if method == "webpay":
        approved = bool(re.match(r"^4242\d{12}$", card))
    elif method == "transferencia":
        approved = True
    else:
        return JSONResponse({"error": "Método no soportado"}, status_code=400)
    if not approved:
        return JSONResponse({"error": "No se pudo procesar el pago"}, status_code=402)
    order_id = str(uuid.uuid4())
    o = Order(order_id=order_id, email=email, items=enriched, amount=amount, status="en preparación",
              timeline=[{"status": "en preparación", "at": now_iso()}])
    orders[order_id] = o
    users[email].orders.append(order_id)
    return {"ok": True, "orderId": order_id, "status": o.status}

@app.get("/api/my-orders", tags=["orders"])
def my_orders(request: Request):
    email = get_session_email(request)
    if not email:
        return JSONResponse({"error": "No autenticado"}, status_code=401)
    ids = users[email].orders
    return {"orders": [orders[i].__dict__ for i in ids if i in orders]}

@app.post("/api/orders/{order_id}/status", tags=["orders"])
def update_status(order_id: str, data: Dict[str, Any]):
    o = orders.get(order_id)
    if not o:
        return JSONResponse({"error": "Pedido no encontrado"}, status_code=404)
    status = str(data.get("status", ""))
    if status not in ["en preparación", "en camino", "entregado"]:
        return JSONResponse({"error": "Estado inválido"}, status_code=400)
    o.status = status
    o.timeline.append({"status": status, "at": now_iso()})
    return {"ok": True, "status": o.status, "timeline": o.timeline}

# ------------------------ CI simulado ------------------------ #
@app.get("/api/ci/status", tags=["ci"])
def ci_status():
    return {"branch": "main", "pipeline": "green", "tests": "passed", "coverage": 0.72}

# ------------------------ Punto de entrada opcional ------------------------ #
if __name__ == "__main__":
    # Para ejecutar: uvicorn este_archivo:app --reload
    # La ejecución directa imprime una ayuda mínima.
    print("Ejecutar con: uvicorn nombre_archivo:app --reload --port 8000")
