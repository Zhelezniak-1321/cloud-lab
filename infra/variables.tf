variable "subscription_id" {
  description = "Azure subscription id"
  type        = string
}

variable "location" {
  description = "Регіон Azure для всіх ресурсів"
  type        = string
  default     = "germanywestcentral"
}

variable "prefix" {
  description = "Префікс імен ресурсів"
  type        = string
  default     = "cloudlab"
}

variable "alert_email" {
  description = "Пошта для бюджету та алертів (задається в terraform.tfvars)"
  type        = string
}

variable "github_repo" {
  description = "Репозиторій GitHub у форматі owner/name - для OIDC федерації"
  type        = string
}

variable "image_tag" {
  description = "Тег образу для першого розгортання; далі тег оновлює CI (хеш коміту)"
  type        = string
  default     = "v1"
}

variable "cache_ttl" {
  description = "TTL кешу GET /posts у секундах; 0 - кеш вимкнено"
  type        = number
  default     = 30
}

variable "budget_amount" {
  description = "Місячний бюджет у валюті підписки"
  type        = number
  default     = 20
}
