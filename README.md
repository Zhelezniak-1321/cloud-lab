# cloud-lab

REST API (Flask + PostgreSQL), розгорнутий в Azure Container Apps через Terraform,
з приватною мережею для бази, автоматичним деплоєм з GitHub Actions (OIDC),
автомасштабуванням, моніторингом, email-алертами та кешем.

Публічна адреса: https://cloudlab-api.happybush-2162a3be.spaincentral.azurecontainerapps.io
(Swagger UI: `/docs`).

## Структура
- `app.py`, `openapi.json`, `Dockerfile`, `compose.yaml`, `requirements.txt`: застосунок і локальний запуск
- `.github/workflows/deploy.yml`: CI/CD (push у `main` → збірка → ACR, тег = хеш коміту → Container App)
- `infra/`: Terraform (реєстр образів, мережа, PostgreSQL, Container App з автомасштабуванням, OIDC для GitHub, дашборд, алерти)
- `loadtest/script.js`: навантажувальний тест k6
- `docs/`: документація до лабораторної
  - [AUTOSCALING.md](docs/AUTOSCALING.md): політика масштабування, дашборд, затримки
  - [LOADTEST.md](docs/LOADTEST.md): сценарій і результати тесту
  - [ALERTS.md](docs/ALERTS.md): email-алерти
  - [CACHE.md](docs/CACHE.md): кеш і порівняння

## API
`GET /health`, `POST /users`, `GET /users/{id}`, `POST /auth/token`, `POST /posts` (потрібен JWT),
`GET /posts`, `GET /posts/{id}`, `GET /cache/stats`, `GET /docs`, `GET /openapi.json`

## Локальний запуск
1. Створи файл `.env` з рядками `POSTGRES_PASSWORD=<будь-який пароль>` і `JWT_SECRET=<будь-який рядок>` (він не потрапляє в репозиторій).
2. `docker compose up --build`
3. API на `http://localhost:8000`, Swagger на `http://localhost:8000/docs`.

## Розгортання в Azure
Потрібні: Azure CLI (`az login`), Terraform, обліковий запис GitHub.

1. У `infra/terraform.tfvars` (файл не в репозиторії) задай:
   ```
   subscription_id = "<id підписки>"
   alert_email     = "<пошта для бюджету й алертів>"
   github_repo     = "<owner>/cloud-lab"
   image_tag       = "<хеш коміту першої збірки>"
   ```
2. Створи реєстр, мережу, базу та ідентичність для GitHub:
   ```
   cd infra
   terraform init
   terraform apply -target=azurerm_federated_identity_credential.github_main \
     -target=azurerm_role_assignment.github_acr_push -target=azurerm_role_assignment.github_app_contributor \
     -target=azurerm_postgresql_flexible_server_database.app -target=azurerm_subnet_network_security_group_association.db
   ```
3. У GitHub задай змінні репозиторію (Settings → Variables, це не секрети): `AZURE_CLIENT_ID`
   (`terraform output github_client_id`), `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `ACR_LOGIN_SERVER`,
   `RESOURCE_GROUP`, `CONTAINER_APP_NAME`. Push у `main` збере образ і відправить його в ACR.
4. Створи решту інфраструктури: `terraform apply` (адреса сервісу буде у виводі `app_url`).
5. Кеш: `terraform apply -var "cache_ttl=30"` (0 = вимкнено).

Далі кожен push у `main` сам збирає образ з тегом `${{ github.sha }}` і оновлює Container App.

## Навантажувальний тест
```
k6 run -e BASE_URL=<app_url> -e VUS=40 loadtest/script.js
```
Параметри та результати: [docs/LOADTEST.md](docs/LOADTEST.md).

## Безпека
Секрети (пароль бази, ключ JWT, ID підписки, пошта) у репозиторій не потрапляють: пароль
бази і ключ JWT генерує Terraform і передає застосунку як секрети Container Apps,
файли `*.tfvars`, `*.tfstate` і `.env` ігноруються через `.gitignore`.
Застосунок отримує образ із реєстру через керовану ідентичність (без паролів), GitHub Actions
входить в Azure через OIDC (без ключів). База знаходиться в приватній підмережі без публічної
адреси, NSG пропускає 5432 лише з підмережі застосунку. `POST /posts` захищено JWT.

## Скріншоти
- Swagger UI за публічною адресою: [docs/img/swagger.jpg](docs/img/swagger.jpg)
- API в хмарі, 401 без токена, база без публічного доступу: [docs/img/cloud-checks.jpg](docs/img/cloud-checks.jpg)
- CD: push у `main` → GitHub Actions: [docs/img/cd-run.jpg](docs/img/cd-run.jpg)
- Нова версія на публічній адресі: [docs/img/cd-new-version.jpg](docs/img/cd-new-version.jpg)
- Дашборд (екземпляри, CPU, запити, CPU бази): [docs/img/dashboard.png](docs/img/dashboard.png)
- Лист алерту «Fired»: [docs/img/alert-fired.webp](docs/img/alert-fired.webp)
- CPU бази під навантаженням: [docs/img/db-cpu.png](docs/img/db-cpu.png)

## Прибирання
Щоб не витрачати кошти: `cd infra && terraform destroy`.
