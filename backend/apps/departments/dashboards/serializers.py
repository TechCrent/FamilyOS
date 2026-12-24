from rest_framework import serializers

from .models import (
    Dashboard,
    DashboardSection,
    DashboardTemplate,
    DashboardWidget,
    FamilyOverviewSnapshot,
    WidgetDefinition,
)


class WidgetDefinitionSerializer(serializers.ModelSerializer):
    class Meta:
        model = WidgetDefinition
        fields = [
            "id",
            "code",
            "title",
            "description",
            "department",
            "data_source",
            "required_permissions",
            "default_width",
            "default_height",
            "min_width",
            "min_height",
            "max_width",
            "max_height",
            "config_schema",
            "is_system",
            "is_enabled",
        ]


class DashboardWidgetSerializer(serializers.ModelSerializer):
    widget = WidgetDefinitionSerializer(read_only=True)
    widget_code = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = DashboardWidget
        fields = [
            "id",
            "widget",
            "widget_code",
            "section",
            "title_override",
            "position_x",
            "position_y",
            "width",
            "height",
            "config",
            "is_visible",
        ]
        read_only_fields = ["id", "widget"]


class DashboardSectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = DashboardSection
        fields = ["id", "title", "position"]


class DashboardSerializer(serializers.ModelSerializer):
    widgets = DashboardWidgetSerializer(many=True, read_only=True)
    sections = DashboardSectionSerializer(many=True, read_only=True)

    class Meta:
        model = Dashboard
        fields = [
            "id",
            "title",
            "description",
            "is_default",
            "layout",
            "template",
            "family_context",
            "widgets",
            "sections",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "widgets", "sections"]


class DashboardTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = DashboardTemplate
        fields = [
            "id",
            "code",
            "title",
            "description",
            "family_group",
            "layout",
            "is_system",
        ]


class FamilyOverviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyOverviewSnapshot
        fields = [
            "id",
            "family_group",
            "hierarchy",
            "department_summaries",
            "generated_at",
        ]
