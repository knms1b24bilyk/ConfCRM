from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import Conference,Contact,Registration,Room,Slot,Talk

@transaction.atomic
def apply(conference,data):
    conference=Conference.objects.select_for_update().get(pk=conference.pk)
    if not conference.is_open or timezone.now()>conference.deadline:
        raise ValidationError("Реєстрацію закрито.")
    contact,_=Contact.objects.get_or_create(email=data["email"].strip().lower(),
                defaults={"name":data["name"],"organization":data["organization"]})
    registration,created=Registration.objects.get_or_create(conference=conference,contact=contact,
                                                           defaults={"kind":data["kind"]})
    if not created: return False
    if registration.kind==Registration.Kind.SPEAKER:
        Talk.objects.create(registration=registration,title=data["title"],abstract=data["abstract"])
    return True

@transaction.atomic
def schedule(conference,talk,room,start_at,end_at):
    conference=Conference.objects.select_for_update().get(pk=conference.pk)
    talk=Talk.objects.select_related("registration").get(pk=talk.pk)
    if not Room.objects.filter(pk=room.pk,conference=conference).exists() or talk.registration.conference_id!=conference.pk:
        raise ValidationError("Доповідь і зал мають належати поточній події.")
    if talk.status!=Talk.Status.APPROVED:
        raise ValidationError("Планувати можна тільки схвалену доповідь.")
    if start_at>=end_at or start_at<conference.start_at or end_at>conference.end_at:
        raise ValidationError("Вкажіть коректний інтервал у межах конференції.")
    overlap=Slot.objects.filter(room__conference=conference,start_at__lt=end_at,end_at__gt=start_at).exclude(talk=talk)
    if overlap.filter(room=room).exists():
        raise ValidationError("Перетин у залі. Оберіть інший час або зал.")
    if overlap.filter(talk__registration__contact=talk.registration.contact).exists():
        raise ValidationError("Перетин у розкладі доповідача.")
    return Slot.objects.update_or_create(talk=talk,defaults={"room":room,"start_at":start_at,"end_at":end_at})[0]

def stats(conference):
    reg=Registration.objects.filter(conference=conference)
    confirmed=reg.filter(status=Registration.Status.CONFIRMED)
    checked=confirmed.filter(checkin__isnull=False).count()
    total=confirmed.count()
    return {"total":reg.count(),"confirmed":total,"checked":checked,"pending":reg.filter(status=Registration.Status.PENDING).count(),
            "pct":round(100*checked/total,1) if total else None}
