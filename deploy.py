import os
import sys
import subprocess
from pathlib import Path
from urllib.parse import urlparse

CONFIG_DIR = "configs"   # carpeta donde guardas tus archivos .conf

# Valores por defecto globales
DEFAULTS = {
    "PHP_VERSION": "8.3",
    "LINUX_USER": "www-data",
    "LINUX_GROUP": "www-data",
    "PROJECT_NAME": "",
    "USE_DB": "false",
    "DB_USER": "homestead",
    "DB_PASS": "public",
    "DB_NAME": "",
}

# Definición de frameworks soportados
FRAMEWORKS = {
    "laravel": {"root": "public", "permissions": ["storage", "bootstrap/cache"]},
    "vue": {"root": "dist", "permissions": []},
    "react": {"root": "build", "permissions": []},
    "angular": {"root": "dist", "permissions": []},
    "django": {"root": "public", "permissions": []},  # ejemplo
}


def load_config(config_file):
    """Carga archivo de configuración y combina con valores por defecto."""
    config = DEFAULTS.copy()
    if os.path.exists(config_file):
        with open(config_file) as f:
            for line in f:
                if "=" in line and not line.strip().startswith("#"):
                    key, value = line.strip().split("=", 1)
                    config[key] = value.strip()
    return config


def run(cmd):
    print(f"→ Ejecutando: {cmd}")
    subprocess.run(cmd, shell=True, check=True)


def get_repo_name(repo_url):
    """Extrae el nombre del repo de la URL (sin .git)."""
    return Path(urlparse(repo_url).path).stem


def choose_config():
    """Lista archivos .conf disponibles y permite elegir uno."""
    configs = list(Path(CONFIG_DIR).glob("*.conf"))
    if not configs:
        print(f"❌ No se encontraron archivos .conf en {CONFIG_DIR}/")
        sys.exit(1)

    if len(sys.argv) > 1:  # argumento en CLI
        config_file = Path(sys.argv[1])
        if not config_file.exists():
            print(f"❌ El archivo {config_file} no existe")
            sys.exit(1)
        return config_file

    if len(configs) == 1:
        return configs[0]

    print("📂 Archivos de configuración disponibles:")
    for i, cfg in enumerate(configs, 1):
        print(f"  {i}. {cfg.name}")

    choice = input("Selecciona un número: ").strip()
    try:
        idx = int(choice) - 1
        return configs[idx]
    except (ValueError, IndexError):
        print("❌ Selección inválida")
        sys.exit(1)


def main():
    config_file = choose_config()
    print(f"✅ Usando configuración: {config_file}\n")

    cfg = load_config(config_file)

    # Datos del proyecto con defaults seguros
    repo = cfg.get("REPO_URL", "") or input("URL del repositorio GitHub: ").strip()
    project = cfg.get("PROJECT_NAME", "") or get_repo_name(repo)
    url = cfg.get("PUBLIC_URL", "") or input("URL de publicación: ").strip()
    framework = cfg.get("FRAMEWORK", "laravel").lower()
    usa_db = (cfg.get("USE_DB", "false").lower() == "true")

    php_version = cfg.get("PHP_VERSION", "") or "8.3"
    linux_user = cfg.get("LINUX_USER", "") or "www-data"
    linux_group = cfg.get("LINUX_GROUP", "") or "www-data"

    dest_path = f"/var/www/{project}"

    # 1. Clonar repositorio
    run(f"sudo git clone {repo} {dest_path}")
    run(f"sudo chown -R {linux_user}:{linux_group} {dest_path}")

    # 2. Permisos
    fw = FRAMEWORKS.get(framework, {"root": "public", "permissions": []})
    for folder in fw["permissions"]:
        run(f"sudo chmod -R 775 {dest_path}/{folder}")

    # 3. Configuración de NGINX
    server_name = url.replace("http://", "").replace("https://", "")
    php_socket = f"unix:/run/php/php{php_version}-fpm.sock"
    nginx_conf = f"/etc/nginx/sites-available/{server_name}"

    nginx_template = f"""
server {{
    listen 80;
    listen [::]:80;
    server_name {server_name};

    root {dest_path}/{fw['root']};
    index index.php index.html index.htm;

    location / {{
        try_files $uri $uri/ /index.php?$query_string;
    }}

    location ~ \.php$ {{
        try_files $uri =404;
        fastcgi_split_path_info ^(.+\\.php)(/.+)$;
        fastcgi_pass {php_socket};
        fastcgi_index index.php;
        include fastcgi_params;
        fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;
        fastcgi_param PATH_INFO $fastcgi_path_info;
    }}

    location ~ /\. {{
        deny all;
    }}

    access_log /var/log/nginx/{server_name}_access.log;
    error_log /var/log/nginx/{server_name}_error.log;
}}
"""
    with open("nginx.conf.tmp", "w") as f:
        f.write(nginx_template)

    run(f"sudo mv nginx.conf.tmp {nginx_conf}")
    run(f"sudo ln -s {nginx_conf} /etc/nginx/sites-enabled/")
    run("sudo systemctl reload nginx")

    # 4. Base de datos
    if usa_db:
        db_user = cfg.get("DB_USER", "") or "homestead"
        db_pass = cfg.get("DB_PASS", "") or "public"
        db_name = cfg.get("DB_NAME", "") or project

        sql = f"""
CREATE DATABASE IF NOT EXISTS {db_name};
CREATE USER IF NOT EXISTS '{db_user}'@'localhost' IDENTIFIED BY '{db_pass}';
GRANT ALL PRIVILEGES ON {db_name}.* TO '{db_user}'@'localhost';
FLUSH PRIVILEGES;
"""
        with open("db.sql", "w") as f:
            f.write(sql)

        run("sudo mysql < db.sql")
        os.remove("db.sql")

    print(f"\n🚀 Proyecto {project} desplegado en {url}")


if __name__ == "__main__":
    main()


