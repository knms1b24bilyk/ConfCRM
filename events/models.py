from django.conf import settings
from django.db import models
from django.db.models import F,Q

class Conference(models.Model):
    title=models.CharField("Назва",max_length=160)
    start_at=models.DateTimeField("Початок")
    end_at=models.DateTimeField("Завершення")
    deadline=models.DateTimeField("Дедлайн реєстрації")
    venue=models.CharField("Місце",max_length=160)
    is_open=models.BooleanField("Відкрити реєстрацію",default=False)
    published=models.BooleanField("Опублікувати програму",default=False)
    class Meta:
        constraints=[models.CheckConstraint(condition=Q(end_at__gt=F("start_at")),name="event_end_after_start"),
                     models.CheckConstraint(condition=Q(deadline__lte=F("end_at")),name="deadline_before_event_end")]
    def __str__(self): return self.title

class Membership(models.Model):
    class Role(models.TextChoices):
        ORGANIZER="organizer","Організатор"
        DESK="desk","Працівник реєстрації"
    conference=models.ForeignKey(Conference,on_delete=models.CASCADE)
    user=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    role=models.CharField(max_length=12,choices=Role)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["conference","user"],name="member_once_per_event")]

class Contact(models.Model):
    name=models.CharField("ПІБ",max_length=140)
    email=models.EmailField("Email",unique=True)
    organization=models.CharField("Організація",max_length=140,blank=True)
    search_name=models.TextField(editable=False,default="")

    def save(self,*args,**kwargs):
        self.search_name=self.name.casefold()
        if kwargs.get("update_fields") is not None and "name" in kwargs["update_fields"]:
            kwargs["update_fields"]={*kwargs["update_fields"],"search_name"}
        return super().save(*args,**kwargs)

    def __str__(self): return self.name

class Registration(models.Model):
    class Kind(models.TextChoices):
        GUEST="guest","Учасник"
        SPEAKER="speaker","Доповідач"
    class Status(models.TextChoices):
        PENDING="pending","Очікує підтвердження"
        CONFIRMED="confirmed","Підтверджено"
        DECLINED="declined","Відхилено"
    conference=models.ForeignKey(Conference,on_delete=models.CASCADE)
    contact=models.ForeignKey(Contact,on_delete=models.PROTECT)
    kind=models.CharField(max_length=10,choices=Kind)
    status=models.CharField(max_length=12,choices=Status,default=Status.PENDING)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["conference","contact"],name="one_registration_per_event")]
    def __str__(self): return self.contact.name

class Interaction(models.Model):
    registration=models.ForeignKey(Registration,on_delete=models.CASCADE)
    channel=models.CharField("Канал",max_length=40)
    note=models.TextField("Нотатка",max_length=800)
    created_at=models.DateTimeField(auto_now_add=True)

class Talk(models.Model):
    class Status(models.TextChoices):
        PENDING="pending","На розгляді"
        APPROVED="approved","Схвалено"
        REVISION="revision","Потрібне уточнення"
        DECLINED="declined","Відхилено"
    registration=models.ForeignKey(Registration,on_delete=models.CASCADE)
    title=models.CharField("Назва доповіді",max_length=160)
    abstract=models.TextField("Анотація",max_length=1500)
    status=models.CharField(max_length=12,choices=Status,default=Status.PENDING)
    decision_note=models.CharField("Внутрішній коментар до рішення",max_length=500,blank=True,default="")
    def __str__(self): return self.title

class Room(models.Model):
    conference=models.ForeignKey(Conference,on_delete=models.CASCADE)
    name=models.CharField("Назва залу",max_length=70)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["conference","name"],name="unique_event_room")]
    def __str__(self): return self.name

class Slot(models.Model):
    talk=models.OneToOneField(Talk,on_delete=models.CASCADE)
    room=models.ForeignKey(Room,on_delete=models.PROTECT)
    start_at=models.DateTimeField("Початок")
    end_at=models.DateTimeField("Завершення")
    class Meta:
        ordering=["start_at","pk"]
        constraints=[models.CheckConstraint(condition=Q(end_at__gt=F("start_at")),name="slot_end_after_start")]

class CheckIn(models.Model):
    registration=models.OneToOneField(Registration,on_delete=models.CASCADE)
    checked_at=models.DateTimeField(auto_now_add=True)
    checked_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
