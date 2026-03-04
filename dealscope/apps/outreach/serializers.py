from rest_framework import serializers

from .models import OutreachMessage


class OutreachMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = OutreachMessage
        fields = ["id", "persona_type", "message_type", "subject", "body", "created_at"]
