# cloud-lab

REST API (Flask + PostgreSQL), розгорнутий в Azure Container Apps через Terraform: приватна мережа для бази, автоматичний деплой з GitHub Actions через OIDC, автомасштабування, моніторинг, сповіщення на email і кешування.

**Публічна адреса:** https://cloudlab-api.happybush-2162a3be.spaincentral.azurecontainerapps.io  
**Swagger UI:** https://cloudlab-api.happybush-2162a3be.spaincentral.azurecontainerapps.io/docs

## Структура

```
.
├── app.py               # Flask REST API (users, posts, JWT, кеш GET /posts)
├── openapi.json         # специфікація OpenAPI 3 для Swagger UI (/docs)
├── requirements.txt     # залежності Python з фіксованими версіями
├── Dockerfile           # образ python:3.12.7-slim, non-root користувач
├── compose.yaml         # локальний запуск: застосунок + PostgreSQL з volume
├── .github/workflows/
│   └── deploy.yml       # CI/CD: push у main -> збірка -> ACR (тег = SHA) -> Container App
├── infra/               # Terraform (azurerm)
│   ├── main.tf          # провайдер, група ресурсів, бюджет, ACR, Log Analytics
│   ├── network.tf       # VNet, підмережі, NSG бази, приватна DNS-зона
│   ├── database.tf      # PostgreSQL Flexible Server (без публічного доступу)
│   ├── app.tf           # середовище і Container App, автомасштабування
│   ├── cicd.tf          # ідентичність для GitHub Actions (OIDC), ролі
│   ├── monitoring.tf    # дашборд з 5 графіками
│   ├── alerts.tf        # action group (email) і правила сповіщень
│   └── variables.tf
├── loadtest/
│   └── script.js        # сценарій k6 «мало записів, багато читань»
└── docs/
    ├── AUTOSCALING.md   # Лаба 2, завд. 1 і 3
    ├── LOADTEST.md      # Лаба 2, завд. 2
    ├── ALERTS.md        # Лаба 2, завд. 4
    ├── CACHE.md         # Лаба 2, завд. 5
    └── img/             # скріншоти
```

## API

| Метод | Шлях | Опис |
|---|---|---|
| GET | `/health` | стан сервісу і версія (хеш коміту); на нього налаштовані probes |
| POST | `/users` | створити користувача `{name, email}` |
| GET | `/users/{id}` | користувач за id |
| POST | `/auth/token` | отримати JWT за `{email}` |
| POST | `/posts` | створити пост `{title, body}`, **потрібен** `Authorization: Bearer <JWT>`, інакше 401 |
| GET | `/posts` | список постів (cache-aside, заголовок `X-Cache: HIT/MISS`) |
| GET | `/posts/{id}` | пост за id |
| GET | `/cache/stats` | влучання/промахи кешу поточного процесу |
| GET | `/docs`, `/openapi.json` | документація OpenAPI / Swagger UI |

## Локальний запуск

```bash
# .env (не комітиться)
POSTGRES_PASSWORD=<будь-який пароль>
JWT_SECRET=<будь-який рядок>

docker compose up --build
# API: http://localhost:8000, Swagger: http://localhost:8000/docs
```

Дані бази зберігаються у volume `pgdata` і переживають `docker compose down` (видаляються лише з `down -v`).

## Розгортання в Azure

Потрібні Azure CLI, Terraform, обліковий запис GitHub.

1. `az login`, потім створити `infra/terraform.tfvars` (у `.gitignore`):
   ```hcl
   subscription_id = "<id підписки>"
   alert_email     = "<пошта для бюджету й алертів>"
   github_repo     = "<owner>/cloud-lab"
   image_tag       = "<хеш коміту першої збірки>"
   ```
2. Перший етап: реєстр, мережа, база, ідентичність для GitHub:
   ```bash
   cd infra && terraform init
   terraform apply -target=azurerm_federated_identity_credential.github_main \
     -target=azurerm_role_assignment.github_acr_push -target=azurerm_role_assignment.github_app_contributor \
     -target=azurerm_postgresql_flexible_server_database.app -target=azurerm_subnet_network_security_group_association.db
   ```
3. У репозиторії GitHub задати змінні (Settings → Variables, це не секрети): `AZURE_CLIENT_ID` (`terraform output github_client_id`), `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `ACR_LOGIN_SERVER`, `RESOURCE_GROUP`, `CONTAINER_APP_NAME`. Push у `main` збирає образ і публікує його в ACR.
4. `terraform apply` створює решту: Container App, дашборд, алерти.

Далі кожен push у `main` автоматично збирає образ з тегом `${{ github.sha }}` і оновлює Container App. Ручних дій не потрібно.

## Навантажувальний тест

```bash
k6 run -e BASE_URL=https://cloudlab-api.happybush-2162a3be.spaincentral.azurecontainerapps.io -e VUS=40 loadtest/script.js
```

Деталі й результати: [docs/LOADTEST.md](docs/LOADTEST.md).

## Безпека

- Секрети не зберігаються в репозиторії. Пароль бази і ключ JWT генерує Terraform (`random_password`), вони передаються в Container App як secrets і доступні застосунку лише через змінні середовища `DATABASE_URL` та `JWT_SECRET`.
- `*.tfvars`, `*.tfstate` і `.env` додано в `.gitignore`.
- GitHub Actions входить в Azure через OIDC (federated identity credential на user-assigned managed identity), довговічних ключів немає. Ідентичність має лише ролі `AcrPush` на реєстр і `Contributor` на групу ресурсів проєкту.
- Container App тягне образ з ACR через managed identity (`AcrPull`), admin-доступ до реєстру вимкнено.
- PostgreSQL розташований у делегованій приватній підмережі без публічної адреси (`public_network_access_enabled = false`). NSG бази пропускає 5432 лише з підмережі застосунку, решту вхідного трафіку заборонено. Ім'я сервера резолвиться через приватну DNS-зону.
- Назовні опубліковано лише HTTPS-ingress Container App (443 → 8000).
- `POST /posts` захищено JWT (HS256, перевірка підпису і терміну дії на сервері). Без токена сервіс відповідає 401.

## Скріншоти

| | |
|---|---|
| Swagger UI за публічною адресою | ![swagger](docs/img/swagger.jpg) |
| API в хмарі, 401 без токена, база без публічного доступу, NSG | ![checks](docs/img/cloud-checks.jpg) |
| CD: push у `main` → GitHub Actions (OIDC) | ![cd-run](docs/img/cd-run.jpg) |
| Нова версія (хеш коміту) на публічній адресі без ручних дій | ![cd-version](docs/img/cd-new-version.jpg) |

## Прибирання

```bash
cd infra && terraform destroy
```

Команда видаляє всі ресурси проєкту (групу `cloudlab-rg` і бюджет).
