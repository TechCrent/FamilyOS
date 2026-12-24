"""Link the decisions made before A9 into each family's chain, oldest first."""

from django.db import migrations


def forwards(apps, schema_editor):
    from apps.platform.approvals.chain import GENESIS, link_hash

    Decision = apps.get_model("approvals", "ApprovalDecision")
    Head = apps.get_model("approvals", "DecisionChainHead")
    families = Decision.objects.order_by().values_list("request__family_group_id", flat=True).distinct()
    for family_id in families:
        seq, prev = 0, GENESIS
        for d in Decision.objects.filter(request__family_group_id=family_id).order_by("created_at", "id"):
            seq += 1
            record = link_hash(seq=seq, prev_hash=prev, decision_id=d.id, request_id=d.request_id,
                               actor_id=d.actor_id, on_behalf_of_id=d.on_behalf_of_id, decision=d.decision,
                               reason=d.reason, conditions=d.conditions, approved_components=d.approved_components,
                               created_at=d.created_at, content_hash=d.content_hash)
            Decision.objects.filter(pk=d.pk).update(chain_seq=seq, prev_hash=prev, record_hash=record)
            prev = record
        Head.objects.update_or_create(family_group_id=family_id, defaults={"seq": seq, "hash": prev if seq else ""})


class Migration(migrations.Migration):
    dependencies = [("approvals", "0004_a9_depth")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
