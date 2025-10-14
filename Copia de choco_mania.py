# Aplicación web sencilla para una chocolatería artesanal llamada ChocoManía
# Usa FastAPI para crear un servidor web con frontend básico incluido

from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
import time
import uuid
import re
from datetime import datetime

# Configuración general
app = FastAPI()
SESSION_COOKIE = "sid"
PASSWORD_RULE = re.compile(r"^(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,}$")

# Datos guardados en memoria
usuarios = {}
sesiones = {}
productos = []
pedidos = {}
tokens_reset = {}

# Crear productos de ejemplo
categorias = ["clasico", "vegano", "sin_azucar", "premium"]
for i in range(1, 21):
    productos.append({
        "id": i,
        "nombre": f"Chocolate {i}",
        "descripcion": "Chocolate artesanal de alta calidad",
        "categoria": categorias[i % len(categorias)],
        "precio": 2000 + i * 100
    })

# Función para obtener hora actual
def hora_actual():
    return datetime.utcnow().isoformat()

# Función para crear hash simple (no seguro)
def hash_simple(texto):
    import base64
    return base64.b64encode(texto.encode()).decode()

# Función para verificar contraseña
def verificar_hash(texto, hash_guardado):
    return hash_simple(texto) == hash_guardado

# Página principal HTML
html_principal = """
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>ChocoManía</title>
<style>
body { font-family: Arial; background-color: #faf4ef; color: #2b1e18; margin: 0; }
header { background-color: #5a2d0c; color: white; padding: 10px; text-align: center; }
main { padding: 20px; max-width: 900px; margin: auto; }
.card { background: white; border-radius: 8px; padding: 15px; margin-bottom: 10px; box-shadow: 0 2px 5px rgba(0,0,0,0.1); }
input, button { padding: 8px; margin: 5px 0; width: 100%; }
button { background-color: #7a4a36; color: white; border: none; cursor: pointer; }
</style>
</head>
<body>
<header><h1>ChocoManía</h1></header>
<main>
<div class="card">
<h2>Crear cuenta</h2>
<form id="form-register">
<input name="email" type="email" placeholder="Email" required>
<input name="password" type="password" placeholder="Contraseña" required>
<button>Registrar</button>
</form>
<div id="msg-reg"></div>
</div>

<div class="card">
<h2>Iniciar sesión</h2>
<form id="form-login">
<input name="email" type="email" placeholder="Email" required>
<input name="password" type="password" placeholder="Contraseña" required>
<button>Entrar</button>
</form>
<div id="msg-login"></div>
</div>

<div class="card">
<h2>Catálogo</h2>
<div id="catalogo"></div>
</div>

<script>
async function postData(url, data){
  const resp = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(data)});
  return resp.json();
}

document.getElementById('form-register').addEventListener('submit', async (e)=>{
  e.preventDefault();
  const datos = Object.fromEntries(new FormData(e.target).entries());
  const r = await postData('/api/register', datos);
  document.getElementById('msg-reg').innerText = r.message || r.error;
});

document.getElementById('form-login').addEventListener('submit', async (e)=>{
  e.preventDefault();
  const datos = Object.fromEntries(new FormData(e.target).entries());
  const r = await postData('/api/login', datos);
  document.getElementById('msg-login').innerText = r.message || r.error;
});

async function cargarCatalogo(){
  const resp = await fetch('/api/catalogo');
  const data = await resp.json();
  const cont = document.getElementById('catalogo');
  cont.innerHTML = '';
  data.items.forEach(p=>{
    const div = document.createElement('div');
    div.className = 'card';
    div.innerHTML = `<strong>${p.nombre}</strong> - $${p.precio} <br>${p.descripcion}`;
    cont.appendChild(div);
  });
}
cargarCatalogo();
</script>
</main>
</body>
</html>
"""

# Ruta principal para mostrar HTML
@app.get("/", response_class=HTMLResponse)
def inicio():
    return html_principal

# Registrar usuario nuevo
@app.post("/api/register")
def registrar_usuario(datos: dict, response: Response):
    email = datos.get("email", "").lower()
    password = datos.get("password", "")
    if not email or not password:
        return JSONResponse({"error": "Faltan datos"}, status_code=400)
    if email in usuarios:
        return JSONResponse({"error": "El usuario ya existe"}, status_code=400)
    if not PASSWORD_RULE.match(password):
        return JSONResponse({"error": "La contraseña no cumple las reglas"}, status_code=400)
    usuarios[email] = {"email": email, "password": hash_simple(password)}
    session_id = str(uuid.uuid4())
    sesiones[session_id] = {"email": email, "ultimo": time.time()}
    response.set_cookie(SESSION_COOKIE, session_id, httponly=True)
    return {"message": "Usuario registrado con éxito"}

# Iniciar sesión
@app.post("/api/login")
def login(datos: dict, response: Response):
    email = datos.get("email", "").lower()
    password = datos.get("password", "")
    user = usuarios.get(email)
    if not user or not verificar_hash(password, user["password"]):
        return JSONResponse({"error": "Credenciales incorrectas"}, status_code=401)
    session_id = str(uuid.uuid4())
    sesiones[session_id] = {"email": email, "ultimo": time.time()}
    response.set_cookie(SESSION_COOKIE, session_id, httponly=True)
    return {"message": "Inicio de sesión exitoso"}

# Ver catálogo
@app.get("/api/catalogo")
def catalogo():
    return {"items": productos}

# Ejecutar servidor
if __name__ == "__main__":
    print("Para ejecutar: uvicorn nombre_archivo:app --reload --port 8000")
