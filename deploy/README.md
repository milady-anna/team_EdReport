# Раздатка на сервере без Docker

Установка рассчитана на Ubuntu 24.04. Нужны SSH, `sudo`, Git и Node.js 22 с npm для сборки интерфейса. Привяжите домен к IP сервера и откройте входящие порты `80` и `443`. Сервисы слушают только `127.0.0.1` на портах `8000–8002`. [Установка Node.js](https://nodejs.org/en/download)

## Отправьте проект в Git

Серверная версия публикуется в ветку `main` репозитория `milady-anna/team_EdReport`. Из локальной папки проекта с настроенным `origin` отправляйте коммиты в эту ветку.

```bash
git push -u origin main
```

## Первая установка на сервере

Подключитесь к серверу по SSH и подставьте свой домен. При клонировании явно укажите ветку `main`.

```bash
sudo install -d -m 0755 -o "$(id -un)" -g "$(id -gn)" /opt/razdatka
git clone --branch main https://github.com/milady-anna/team_EdReport.git /opt/razdatka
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

## Подключение Yandex Cloud

Обновите приложение по инструкции ниже, чтобы установить новую версию службы `razdatka-generation`. У API-ключа сервисного аккаунта должны быть области `yc.ai.models.viewer` и `yc.ai.foundationModels.execute`, а у аккаунта в каталоге должна быть роль `ai.languageModels.user`. [Настройка доступа к каталогу моделей](https://aistudio.yandex.ru/ru/docs/ai-studio/operations/models/get) · [Настройка доступа к генерации](https://aistudio.yandex.ru/ru/docs/ai-studio/operations/generation/completions-structured)

```bash
sudo test -e /etc/razdatka/yandex.env || sudo install -m 0600 /dev/null /etc/razdatka/yandex.env
sudoedit /etc/razdatka/yandex.env
```

Добавьте в файл ключ и идентификатор каталога.

```dotenv
YANDEX_CLOUD_API_KEY=ВАШ_КЛЮЧ
YANDEX_CLOUD_FOLDER_ID=ID_КАТАЛОГА
```

```bash
sudo systemctl restart razdatka-generation
curl -fsS http://127.0.0.1:8000/api/models
```

В блоке «Модели ИИ» появятся текстовые модели, доступные в каталоге. GigaChat остаётся вариантом по умолчанию. Чтобы назначить модель Yandex Cloud по умолчанию, добавьте `GENERATION_MODE=yandex` в `/etc/razdatka/yandex.env` и перезапустите службу.

## Обновление

После `git push` выполните команды на сервере с тем же доменом.

```bash
cd /opt/razdatka
git pull --ff-only
npm --prefix frontend ci --include=dev
npm --prefix frontend run build
sudo bash deploy/install.sh razdatka.example.org
```

Библиотека и история хранятся в `/var/lib/razdatka/gateway.sqlite3`. Ключи и пароль сайта хранятся отдельно от Git в `/etc/razdatka/gigachat.key`, `/etc/razdatka/yandex.env` и `/etc/nginx/razdatka.htpasswd`.
