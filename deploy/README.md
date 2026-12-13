# Раздатка на сервере без Docker

Установка рассчитана на Ubuntu 24.04. Нужны SSH, `sudo`, Git и Node.js 22 с npm для сборки интерфейса. Привяжите домен к IP сервера и откройте входящие порты `80` и `443`. Сервисы слушают только `127.0.0.1` на портах `8000–8002`. [Установка Node.js](https://nodejs.org/en/download)

## Отправьте проект в Git

Создайте пустой удалённый репозиторий и замените адрес в первой команде. Выполните команды на компьютере из папки проекта.

```bash
git remote add origin git@github.com:OWNER/REPOSITORY.git
git push -u origin main
```

## Первая установка на сервере

Подключитесь к серверу по SSH. Для приватного репозитория серверу нужен доступ на чтение. Подставьте адрес своего репозитория и домен.

```bash
sudo install -d -m 0755 -o "$(id -un)" -g "$(id -gn)" /opt/razdatka
git clone git@github.com:OWNER/REPOSITORY.git /opt/razdatka
cd /opt/razdatka
npm --prefix frontend ci --include=dev
npm --prefix frontend run build
sudo bash deploy/install.sh razdatka.example.org
```

Установщик запросит **ключ авторизации GigaChat** и пароль для входа на сайт под именем `teacher`. Certbot при первом запуске запросит подтверждение условий Let's Encrypt. Откройте сайт через `https://`, войдите и сгенерируйте материал из встроенной программы. Сайт работает через Nginx, а systemd запускает сервисы после перезагрузки. [Авторизация в GigaChat](https://developers.sber.ru/docs/ru/gigachat/api/reference/rest/gigachat-api) · [Как Certbot подтверждает домен](https://eff-certbot.readthedocs.io/en/stable/using.html#webroot)

## Ключ, модель и журналы

Для замены ключа вставьте его одной строкой в `/etc/razdatka/gigachat.key` и перезапустите генерацию. Для личного ключа по умолчанию используется `GIGACHAT_API_PERS` и модель `GigaChat-2`. Если у ключа другая область доступа, укажите её строкой `GIGACHAT_SCOPE=…` в `/etc/razdatka/gigachat.env`. В этом же файле можно задать `GIGACHAT_MODEL=…`.

```bash
sudoedit /etc/razdatka/gigachat.key
sudo systemctl restart razdatka-generation
curl -fsS http://127.0.0.1:8000/api/health
sudo journalctl -u razdatka-generation -n 50 --no-pager
```

Ответ `{"status":"ok","mode":"gigachat"}` подтверждает готовность сервиса по локальным настройкам. Первая генерация проверяет ключ и соединение с GigaChat. При проблеме генерация возвращает ошибку, деморежим на сервере не включается. [Сертификаты GigaChat](https://developers.sber.ru/docs/ru/gigachat/certificates)

Для смены пароля сайта выполните `sudo htpasswd -B /etc/nginx/razdatka.htpasswd teacher`.

## Обновление

После `git push` выполните команды на сервере с тем же доменом.

```bash
cd /opt/razdatka
git pull --ff-only
npm --prefix frontend ci --include=dev
npm --prefix frontend run build
sudo bash deploy/install.sh razdatka.example.org
```

Библиотека и история хранятся в `/var/lib/razdatka/gateway.sqlite3`, ключ в `/etc/razdatka/gigachat.key`, а пароль сайта в `/etc/nginx/razdatka.htpasswd`. Эти файлы хранятся отдельно от Git.
