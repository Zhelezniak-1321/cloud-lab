# Панель моніторингу (Лаба 2, завд. 3): 5 графіків.
# Метрики Container App + p95 латентності з логів застосунку (Log Analytics).

locals {
  app_id = azurerm_container_app.api.id

  # aggregationType: 1 = Sum, 2 = Min, 3 = Max, 4 = Avg
  metric_tiles = [
    {
      title   = "Екземпляри (фактична кількість, max/avg)"
      metrics = [{ name = "Replicas", agg = 3, label = "Replicas (max)" }, { name = "Replicas", agg = 4, label = "Replicas (avg)" }]
      filter  = null
    },
    {
      title   = "CPU, % від ліміту контейнера"
      metrics = [{ name = "CpuPercentage", agg = 4, label = "CPU avg %" }, { name = "CpuPercentage", agg = 3, label = "CPU max %" }]
      filter  = null
    },
    {
      title   = "Запити за хвилину"
      metrics = [{ name = "Requests", agg = 1, label = "Requests" }]
      filter  = null
    },
    {
      title   = "Відповіді 5xx"
      metrics = [{ name = "Requests", agg = 1, label = "5xx" }]
      filter  = "5xx"
    },
  ]

  metric_parts = [
    for i, t in local.metric_tiles : {
      position = { x = (i % 2) * 6, y = floor(i / 2) * 4, colSpan = 6, rowSpan = 4 }
      metadata = {
        inputs = [{ name = "options", isOptional = true }, { name = "sharedTimeRange", isOptional = true }]
        type   = "Extension/HubsExtension/PartType/MonitorChartPart"
        settings = {
          content = {
            options = {
              chart = merge({
                metrics = [for m in t.metrics : {
                  resourceMetadata    = { id = local.app_id }
                  name                = m.name
                  aggregationType     = m.agg
                  namespace           = "microsoft.app/containerapps"
                  metricVisualization = { displayName = m.label }
                }]
                title     = t.title
                titleKind = 2
                visualization = {
                  chartType           = 2
                  legendVisualization = { isVisible = true, position = 2, hideSubtitle = false }
                  axisVisualization   = { x = { isVisible = true, axisType = 2 }, y = { isVisible = true, axisType = 1 } }
                }
                timespan = { relative = { duration = 3600000 }, showUTCTime = false, grain = 1 }
                }, t.filter == null ? {} : {
                filterCollection = { filters = [{ key = "statusCodeCategory", operator = 0, values = [t.filter] }] }
              })
            }
          }
        }
      }
    }
  ]

  p95_query = <<-KQL
    ContainerAppConsoleLogs_CL
    | where ContainerAppName_s == "${azurerm_container_app.api.name}"
    | where Log_s startswith "{\"type\": \"request\""
    | extend d = parse_json(Log_s)
    | summarize p95_ms = percentile(todouble(d.duration_ms), 95), p50_ms = percentile(todouble(d.duration_ms), 50) by bin(TimeGenerated, 1m)
    | render timechart
  KQL

  p95_part = {
    position = { x = 0, y = 8, colSpan = 12, rowSpan = 4 }
    metadata = {
      inputs = [
        { name = "resourceTypeMode", isOptional = true },
        { name = "ComponentId", isOptional = true },
        { name = "Scope", value = { resourceIds = [azurerm_log_analytics_workspace.main.id] }, isOptional = true },
        { name = "PartId", value = "p95-latency", isOptional = true },
        { name = "Version", value = "2.0", isOptional = true },
        { name = "TimeRange", value = "PT1H", isOptional = true },
        { name = "DashboardId", isOptional = true },
        { name = "DraftRequestParameters", isOptional = true },
        { name = "Query", value = local.p95_query, isOptional = true },
        { name = "ControlType", value = "FrameControlChart", isOptional = true },
        { name = "SpecificChart", value = "Line", isOptional = true },
        { name = "PartTitle", value = "Латентність p95 / p50, мс (з логів застосунку)", isOptional = true },
        { name = "PartSubTitle", value = azurerm_log_analytics_workspace.main.name, isOptional = true },
        { name = "Dimensions", value = {
          xAxis       = { name = "TimeGenerated", type = "datetime" }
          yAxis       = [{ name = "p95_ms", type = "real" }, { name = "p50_ms", type = "real" }]
          splitBy     = []
          aggregation = "Sum"
        }, isOptional = true },
        { name = "LegendOptions", value = { isEnabled = true, position = "Bottom" }, isOptional = true },
        { name = "IsQueryContainTimeRange", value = false, isOptional = true },
      ]
      type     = "Extension/Microsoft_OperationsManagementSuite_Workspace/PartType/LogsDashboardPart"
      settings = {}
    }
  }
}

resource "azurerm_portal_dashboard" "main" {
  name                = "${var.prefix}-dashboard"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tags                = { "hidden-title" = "cloud-lab: autoscaling" }

  dashboard_properties = jsonencode({
    lenses = {
      "0" = {
        order = 0
        parts = { for i, p in concat(local.metric_parts, [local.p95_part]) : tostring(i) => p }
      }
    }
    metadata = {
      model = {
        timeRange = { value = { relative = { duration = 1, timeUnit = 1 } }, type = "MsPortalFx.Composition.Configuration.ValueTypes.TimeRange" }
      }
    }
  })
}

output "dashboard_url" {
  value = "https://portal.azure.com/#@/dashboard/arm${azurerm_portal_dashboard.main.id}"
}
