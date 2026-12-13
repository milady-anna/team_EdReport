#!/usr/bin/env bash
set -euo pipefail
umask 022

app_dir=/opt/razdatka
deploy_dir="$app_dir/deploy"
conf_dir=/etc/razdatka
key_file="$conf_dir/gigachat.key"
auth_file=/etc/nginx/razdatka.htpasswd
acme_dir=/var/www/razdatka-acme
domain=${1:-}
domain_label='[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?'

if (( EUID != 0 )) || [[ ! $domain =~ ^($domain_label\.)+$domain_label$ ]]; then
  printf 'Запуск: sudo bash /opt/razdatka/deploy/install.sh ваш.домен (укажите домен латиницей)\n' >&2
  exit 1
fi
domain=${domain,,}
if [[ ! -f "$app_dir/frontend/dist/index.html" ]]; then
  printf 'Соберите интерфейс в %s командой npm --prefix frontend run build.\n' "$app_dir" >&2
  exit 1
fi

apt-get update
apt-get install -y python3.12-venv nginx certbot apache2-utils fonts-liberation ca-certificates curl openssl

if ! id razdatka >/dev/null 2>&1; then
  useradd --system --user-group --home-dir /var/lib/razdatka --shell /usr/sbin/nologin razdatka
fi

install -d -m 0755 "$conf_dir" "$acme_dir"
if [[ ! -s $key_file ]]; then
  read -rsp 'Вставьте ключ авторизации GigaChat и нажмите Enter: ' gigachat_key
  printf '\n'
  if [[ ! $gigachat_key =~ [^[:space:]] ]]; then
    printf 'Ключ пуст. Повторите запуск установщика.\n' >&2
    exit 1
  fi
  (umask 077; printf '%s\n' "$gigachat_key" > "$key_file")
  unset gigachat_key
fi
chmod 0600 "$key_file"

if [[ ! -s "$conf_dir/gigachat-ca.pem" ]]; then
  cert_dir=$(mktemp -d)
  trap 'rm -rf -- "$cert_dir"' EXIT
  cert_url=https://gu-st.ru/content/lending
  curl -fsSL --retry 2 --max-time 45 "$cert_url/russian_trusted_root_ca_pem.crt" -o "$cert_dir/root.crt"
  curl -fsSL --retry 2 --max-time 45 "$cert_url/russian_trusted_sub_ca_pem.crt" -o "$cert_dir/sub.crt"
  openssl verify -CAfile "$cert_dir/root.crt" "$cert_dir/sub.crt"
  { cat "$cert_dir/root.crt"; printf '\n'; cat "$cert_dir/sub.crt"; printf '\n'; } > "$cert_dir/bundle.pem"
  install -m 0644 "$cert_dir/bundle.pem" "$conf_dir/gigachat-ca.pem"
fi

python3.12 -m venv "$app_dir/.venv"
python="$app_dir/.venv/bin/python"
"$python" -m pip install --prefer-binary \
  -r "$app_dir/services/documents/requirements.txt" \
  -r "$app_dir/services/gateway/requirements.txt" \
  -r "$app_dir/services/generation/requirements.txt"

install -m 0644 "$deploy_dir"/systemd/razdatka-*.service /etc/systemd/system/
systemctl daemon-reload
services=(razdatka-documents razdatka-generation razdatka-gateway)
systemctl enable "${services[@]}"
systemctl restart "${services[@]}"
if ! health=$(curl -fsS --max-time 3 --retry 8 --retry-connrefused --retry-max-time 15 http://127.0.0.1:8002/health) \
    || ! "$python" -c 'import json, sys; sys.exit(json.load(sys.stdin).get("mode") != "gigachat")' <<< "$health"; then
  printf 'GigaChat не запустился. Журнал: sudo journalctl -u razdatka-generation -n 50\n' >&2
  exit 1
fi
curl -fsS --max-time 3 --retry 4 --retry-connrefused http://127.0.0.1:8000/health >/dev/null
curl -fsS --max-time 3 --retry 4 --retry-connrefused http://127.0.0.1:8001/health >/dev/null

if [[ ! -s $auth_file ]]; then
  printf 'Задайте пароль для пользователя teacher на сайте.\n'
  (umask 077; htpasswd -cB "$auth_file" teacher)
fi
chown root:www-data "$auth_file"
chmod 0640 "$auth_file"

enable_site() {
  local name=$1
  sed "s/__DOMAIN__/$domain/g" "$deploy_dir/nginx/$name.conf" > "/etc/nginx/sites-available/$name.conf"
  ln -sfn "/etc/nginx/sites-available/$name.conf" "/etc/nginx/sites-enabled/$name.conf"
  nginx -t
  systemctl reload nginx
}

systemctl enable --now nginx
enable_site razdatka-http
certbot certonly --webroot -w "$acme_dir" --cert-name "$domain" -d "$domain" \
  --keep-until-expiring --deploy-hook 'systemctl reload nginx'
enable_site razdatka-https
systemctl enable --now certbot.timer

printf 'Раздатка доступна на https://%s/ (логин teacher).\n' "$domain"
