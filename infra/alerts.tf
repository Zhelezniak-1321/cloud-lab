resource "azurerm_monitor_action_group" "email" {
  name                = "${local.name}-email"
  resource_group_name = azurerm_resource_group.main.name
  short_name          = "cloudlab"

  email_receiver {
    name                    = "owner"
    email_address           = var.alert_email
    use_common_alert_schema = true
  }
}

# Лаба 2, завд. 4: досягнута максимальна кількість екземплярів.
# auto_mitigate = true -> Azure надсилає другий лист "Resolved",
# коли умова перестає виконуватись.
resource "azurerm_monitor_metric_alert" "max_replicas" {
  name                = "${local.name}-max-replicas"
  resource_group_name = azurerm_resource_group.main.name
  scopes              = [azurerm_container_app.api.id]
  description         = "Container App досяг максимальної кількості екземплярів (4)"
  severity            = 2
  frequency           = "PT1M"
  window_size         = "PT1M"
  auto_mitigate       = true

  criteria {
    metric_namespace = "Microsoft.App/containerApps"
    metric_name      = "Replicas"
    aggregation      = "Maximum"
    operator         = "GreaterThanOrEqual"
    threshold        = 4
  }

  action {
    action_group_id = azurerm_monitor_action_group.email.id
  }
}

# Лаба 1, бонус 7: помилки 5xx
resource "azurerm_monitor_metric_alert" "errors_5xx" {
  name                = "${local.name}-5xx"
  resource_group_name = azurerm_resource_group.main.name
  scopes              = [azurerm_container_app.api.id]
  description         = "Більше 10 відповідей 5xx за 5 хвилин"
  severity            = 1
  frequency           = "PT1M"
  window_size         = "PT5M"
  auto_mitigate       = true

  criteria {
    metric_namespace = "Microsoft.App/containerApps"
    metric_name      = "Requests"
    aggregation      = "Total"
    operator         = "GreaterThan"
    threshold        = 10

    dimension {
      name     = "statusCodeCategory"
      operator = "Include"
      values   = ["5xx"]
    }
  }

  action {
    action_group_id = azurerm_monitor_action_group.email.id
  }
}
