import os
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.utils import timezone
from events.models import Conference,Contact,Membership,Registration,Talk,Room,CheckIn
from events.services import schedule

class Command(BaseCommand):
    help="Наповнення локального демонстраційного середовища вигаданими даними"
    @transaction.atomic
    def handle(self,*args,**kwargs):
        if not settings.DEBUG: raise CommandError("Доступно лише в локальному режимі CRM_DEBUG=1.")
        password=os.environ.get("CRM_DEMO_PASSWORD","")
        if len(password)<10: raise CommandError("Встановіть CRM_DEMO_PASSWORD (не менше 10 символів).")
        User=get_user_model()
        if Conference.objects.exists() or Contact.objects.exists() or User.objects.filter(username__in=("organizer","desk")).exists():
            raise CommandError("Демонстраційні дані можна додати лише в чисту базу без наявних подій, контактів і демоакаунтів.")
        org,_=User.objects.get_or_create(username="organizer")
        desk,_=User.objects.get_or_create(username="desk")
        for u in (org,desk):
            u.set_password(password);u.save(update_fields=["password"])
        event=Conference.objects.filter(title="Data & Science 2027 (демо)").first()
        if not event:
            start=(timezone.localtime()+timedelta(days=14)).replace(hour=10,minute=0,second=0,microsecond=0)
            event=Conference.objects.create(title="Data & Science 2027 (демо)",venue="Навчальний центр",
                        start_at=start,end_at=start+timedelta(hours=6),deadline=start+timedelta(hours=4),is_open=True)
        for u,r in [(org,Membership.Role.ORGANIZER),(desk,Membership.Role.DESK)]:
            Membership.objects.update_or_create(conference=event,user=u,defaults={"role":r})
        rows=[
          ("Олена Демо","olena@example.test","Дані в дослідницьких проєктах","confirmed"),
          ("Максим Демо","maksym@example.test","Візуалізація відкритих даних","confirmed"),
          ("Наталія Демо","nataliia@example.test","","confirmed"),
          ("Андрій Демо","andrii@example.test","","pending"),
        ]
        a,_=Room.objects.get_or_create(conference=event,name="Зал А")
        Room.objects.get_or_create(conference=event,name="Зал Б")
        for ix,(name,email,title,status) in enumerate(rows):
            c,_=Contact.objects.get_or_create(email=email,defaults={"name":name,"organization":"Демонстраційна група"})
            reg,_=Registration.objects.get_or_create(conference=event,contact=c,defaults={"status":status,"kind":"speaker" if title else "guest"})
            if title:
                talk,_=Talk.objects.get_or_create(registration=reg,title=title,defaults={"abstract":"Приклад доповіді на вигаданих даних.","status":"approved"})
                if talk.status=="approved":
                    begin=event.start_at+timedelta(minutes=ix*30)
                    schedule(event,talk,a,begin,begin+timedelta(minutes=30))
            if ix==2 and reg.status=="confirmed":
                CheckIn.objects.get_or_create(registration=reg,defaults={"checked_by":desk})
        event.published=True
        event.save(update_fields=["published"])
        self.stdout.write(self.style.SUCCESS(f"Демо створено: /events/{event.pk}/. Користувачі: organizer, desk."))
