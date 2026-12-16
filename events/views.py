import csv
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction
from django.http import Http404,HttpResponse
from django.db.models import Q
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.views.decorators.http import require_POST
from . import services
from .forms import ApplyForm,ConferenceForm,ContactEditForm,InteractionForm,MembershipForm,RoomForm,SlotForm
from .models import Conference,Contact,Membership,Registration,Room,Slot,Talk,CheckIn

def _member(user,pk,organizer=False):
    conference=get_object_or_404(Conference,pk=pk)
    role=Membership.objects.filter(conference=conference,user=user).values_list("role",flat=True).first()
    if not role or (organizer and role!=Membership.Role.ORGANIZER):
        raise PermissionDenied
    return conference,role

def _unpublish_if_empty(event):
    if event.published and not Slot.objects.filter(room__conference=event).exists():
        event.published=False
        event.save(update_fields=["published"])


def home(request):
    events=Conference.objects.filter(is_open=True,deadline__gte=timezone.now()).order_by("start_at")|Conference.objects.filter(published=True)
    return render(request,"events/home.html",{"events":events.order_by("start_at","pk")})

def public(request,pk):
    event=get_object_or_404(Conference,pk=pk)
    opened=event.is_open and event.deadline>=timezone.now()
    if not opened and not event.published:
        raise Http404
    slots=Slot.objects.filter(room__conference=event,talk__status=Talk.Status.APPROVED).select_related("talk__registration__contact","room") if event.published else []
    return render(request,"events/public.html",{"event":event,"opened":opened,"slots":slots})

def application(request,pk):
    event=get_object_or_404(Conference,pk=pk,is_open=True,deadline__gte=timezone.now())
    form=ApplyForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        try:
            services.apply(event,form.cleaned_data)
        except ValidationError as err:
            form.add_error(None,err)
        else:
            # Same reply for first and repeated submissions: no disclosure of existing accounts.
            messages.success(request,"Заявку прийнято до обробки. Повторна подача не створює дубліката.")
            return redirect("public",pk)
    return render(request,"events/form.html",{"form":form,"heading":"Заявка на участь","sub":event.title})

@login_required
def dashboard(request):
    memberships=Membership.objects.filter(user=request.user).select_related("conference").order_by("conference__start_at")
    can_create=request.user.is_staff or memberships.filter(role=Membership.Role.ORGANIZER).exists()
    return render(request,"events/dashboard.html",{"memberships":memberships,"can_create":can_create})

@login_required
def new(request):
    if not (request.user.is_staff or Membership.objects.filter(user=request.user,role=Membership.Role.ORGANIZER).exists()):
        raise PermissionDenied
    form=ConferenceForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        with transaction.atomic():
            event=form.save()
            Membership.objects.create(conference=event,user=request.user,role=Membership.Role.ORGANIZER)
        return redirect("workspace",event.pk)
    return render(request,"events/form.html",{"form":form,"heading":"Нова конференція","sub":"Час указано за Києвом."})

@login_required
def workspace(request,pk):
    event,role=_member(request.user,pk)
    organizer=role==Membership.Role.ORGANIZER
    entries=Registration.objects.filter(conference=event).select_related("contact","checkin").order_by("contact__name","pk")
    q=request.GET.get("q","").strip()[:140]
    if q:
        entries=entries.filter(Q(contact__search_name__contains=q.casefold())|Q(contact__email__icontains=q))
    state_filter=request.GET.get("status","")
    if state_filter in Registration.Status.values:
        entries=entries.filter(status=state_filter)
    from django.core.paginator import Paginator
    entries=Paginator(entries,25).get_page(request.GET.get("page"))
    data={"event":event,"organizer":organizer,"entries":entries,"q":q,
          "status_filter":state_filter,"statuses":Registration.Status.choices,
          "registration_open":event.is_open and event.deadline>=timezone.now()}
    if organizer:
        data.update(talks=Talk.objects.filter(registration__conference=event).select_related("registration__contact"),
                    slots=Slot.objects.filter(room__conference=event).select_related("talk","room"),
                    stats=services.stats(event))
    return render(request,"events/workspace.html",data)

@login_required
def contact(request,pk,rid):
    event,role=_member(request.user,pk)
    organizer=role==Membership.Role.ORGANIZER
    reg=get_object_or_404(Registration.objects.select_related("contact"),conference=event,pk=rid)
    form=InteractionForm()
    if request.method=="POST":
        action=request.POST.get("action")
        if action=="checkin":
            with transaction.atomic():
                reg=Registration.objects.select_for_update().get(pk=rid,conference=event)
                if reg.status!=Registration.Status.CONFIRMED:
                    messages.error(request,"Спочатку потрібно підтвердити реєстрацію.")
                else:
                    _,created=CheckIn.objects.get_or_create(registration=reg,defaults={"checked_by":request.user})
                    messages.success(request,"Присутність відмічено." if created else "Присутність уже відмічено.")
            return redirect("contact",pk,rid)
        if not organizer:
            raise PermissionDenied
        if action=="status":
            value=request.POST.get("status")
            if value not in Registration.Status.values:
                return HttpResponse("Некоректний статус.",status=400)
            with transaction.atomic():
                reg=Registration.objects.select_for_update().get(pk=rid,conference=event)
                if value!=Registration.Status.CONFIRMED and CheckIn.objects.filter(registration=reg).exists():
                    messages.error(request,"Не можна змінити статус після відмітки присутності.")
                else:
                    reg.status=value
                    reg.save(update_fields=["status"])
                    messages.success(request,"Статус змінено.")
            return redirect("contact",pk,rid)
        if action=="note":
            form=InteractionForm(request.POST)
            if form.is_valid():
                note=form.save(commit=False); note.registration=reg; note.save()
                messages.success(request,"Нотатку додано.")
                return redirect("contact",pk,rid)
        else:
            return HttpResponse("Некоректна дія.",status=400)
    history=[]
    if organizer:
        event_ids=Membership.objects.filter(user=request.user,role=Membership.Role.ORGANIZER).values("conference")
        history=(Registration.objects.filter(contact=reg.contact,conference__in=event_ids)
                 .exclude(pk=reg.pk).select_related("conference","checkin")
                 .prefetch_related("interaction_set").order_by("-conference__start_at","-pk"))
    return render(request,"events/contact.html",{"history":history,"event":event,"registration":reg,"organizer":organizer,
                  "notes":reg.interaction_set.order_by("-created_at") if organizer else [],"form":form,
                  "choices":Registration.Status.choices})

@login_required
@require_POST
def review(request,pk,tid):
    event,_=_member(request.user,pk,organizer=True)
    status=request.POST.get("status")
    if status not in Talk.Status.values:
        return HttpResponse("Некоректне рішення.",status=400)
    note=request.POST.get("decision_note","").strip()
    if len(note)>500:
        messages.error(request,"Коментар до рішення має містити не більш як 500 символів.")
        return redirect("workspace",pk)
    with transaction.atomic():
        locked=Conference.objects.select_for_update().get(pk=pk)
        talk=get_object_or_404(Talk,pk=tid,registration__conference=event)
        talk.status=status
        talk.decision_note=note
        talk.save(update_fields=["status","decision_note"])
        if status!=Talk.Status.APPROVED:
            Slot.objects.filter(talk=talk).delete()
            _unpublish_if_empty(locked)
    messages.success(request,"Рішення щодо доповіді збережено.")
    return redirect("workspace",pk)

@login_required
def room(request,pk):
    event,_=_member(request.user,pk,organizer=True)
    form=RoomForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        _,created=Room.objects.get_or_create(conference=event,name=form.cleaned_data["name"])
        if created:
            return redirect("workspace",pk)
        form.add_error("name","Цей зал уже існує.")
    return render(request,"events/form.html",{"form":form,"heading":"Додати зал","sub":event.title,"event":event})

@login_required
def plan(request,pk):
    event,_=_member(request.user,pk,organizer=True)
    existing=None
    if "talk" in request.GET:
        try:
            tid=int(request.GET["talk"])
        except ValueError:
            raise Http404
        if not 0<tid<2**63:
            raise Http404
        existing=get_object_or_404(Slot,talk_id=tid,room__conference=event)
    initial=({"talk":existing.talk_id,"room":existing.room_id,
              "start_at":timezone.localtime(existing.start_at).strftime("%Y-%m-%dT%H:%M"),
              "end_at":timezone.localtime(existing.end_at).strftime("%Y-%m-%dT%H:%M")}
             if existing else None)
    form=SlotForm(request.POST if request.method=="POST" else None,conference=event,initial=initial)
    if request.method=="POST" and form.is_valid():
        try:
            services.schedule(event,**form.cleaned_data)
        except ValidationError as err:
            form.add_error(None,err)
        else:
            messages.success(request,"Слот збережено.")
            return redirect("workspace",pk)
    return render(request,"events/form.html",{"form":form,"heading":"Запланувати доповідь",
                  "sub":"Доступні лише схвалені доповіді. Час за Києвом.","event":event})

@login_required
@require_POST
def state(request,pk):
    event,_=_member(request.user,pk,organizer=True)
    field=request.POST.get("field")
    if field not in ("is_open","published"):
        return HttpResponse("Некоректна дія.",status=400)
    desired=request.POST.get("value")
    if desired not in (None,"0","1"):
        return HttpResponse("Некоректний стан.",status=400)
    with transaction.atomic():
        event=Conference.objects.select_for_update().get(pk=pk)
        value=(desired=="1") if desired is not None else not getattr(event,field)
        if value and field=="published" and not Slot.objects.filter(room__conference=event,talk__status=Talk.Status.APPROVED).exists():
            messages.error(request,"Додайте хоча б один слот до програми.")
            return redirect("workspace",pk)
        if value and field=="is_open" and event.deadline<timezone.now():
            messages.error(request,"Дедлайн реєстрації вже минув.")
            return redirect("workspace",pk)
        setattr(event,field,value)
        event.save(update_fields=[field])
    return redirect("workspace",pk)

@login_required
def export(request,pk):
    event,_=_member(request.user,pk,organizer=True)
    summary=services.stats(event)
    response=HttpResponse("\ufeff",content_type="text/csv; charset=utf-8")
    response["Content-Disposition"]='attachment; filename="attendance.csv"'
    writer=csv.writer(response,delimiter=";")
    writer.writerow(["Усього заявок","Підтверджено","Присутні","Явка, %"])
    writer.writerow([summary["total"],summary["confirmed"],summary["checked"],summary["pct"] if summary["pct"] is not None else ""])
    return response


@login_required
def edit(request,pk):
    event,_=_member(request.user,pk,organizer=True)
    with transaction.atomic():
        event=Conference.objects.select_for_update().get(pk=pk)
        _member(request.user,pk,organizer=True)
        form=ConferenceForm(request.POST if request.method=="POST" else None,instance=event)
        if request.method=="POST" and form.is_valid():
            start=form.cleaned_data["start_at"]
            end=form.cleaned_data["end_at"]
            if Slot.objects.filter(room__conference=event).filter(Q(start_at__lt=start)|Q(end_at__gt=end)).exists():
                form.add_error(None,"Змінені дати залишають заплановані виступи поза межами конференції.")
            else:
                form.save()
                messages.success(request,"Налаштування конференції збережено.")
                return redirect("workspace",pk)
    return render(request,"events/form.html",{"form":form,"heading":"Редагувати конференцію","event":event,"sub":"Час указано за Києвом."})


@login_required
@require_POST
def unschedule(request,pk,sid):
    event,_=_member(request.user,pk,organizer=True)
    with transaction.atomic():
        event=Conference.objects.select_for_update().get(pk=pk)
        get_object_or_404(Slot,pk=sid,room__conference=event).delete()
        _unpublish_if_empty(event)
    messages.success(request,"Виступ вилучено з програми.")
    return redirect("workspace",pk)


@login_required
def team(request,pk):
    event,_=_member(request.user,pk,organizer=True)
    form=MembershipForm(request.POST if request.method=="POST" else None)
    if request.method=="POST":
        with transaction.atomic():
            Conference.objects.select_for_update().get(pk=pk)
            _member(request.user,pk,organizer=True)
            if request.POST.get("action")=="remove":
                try:
                    mid=int(request.POST.get("member","0"))
                except ValueError:
                    raise Http404
                if not 0<mid<2**63:
                    raise Http404
                member=get_object_or_404(Membership,conference=event,pk=mid)
                if member.user_id==request.user.pk:
                    messages.error(request,"Не можна вилучити власний доступ.")
                else:
                    member.delete()
                    messages.success(request,"Доступ працівника вилучено.")
                return redirect("team",pk)
            if form.is_valid():
                user=form.cleaned_data["username"]
                if user.pk==request.user.pk and form.cleaned_data["role"]!=Membership.Role.ORGANIZER:
                    form.add_error("role","Не можна змінити власну роль на працівника реєстрації.")
                else:
                    Membership.objects.update_or_create(conference=event,user=user,defaults={"role":form.cleaned_data["role"]})
                    messages.success(request,"Роль збережено.")
                    return redirect("team",pk)
    members=Membership.objects.filter(conference=event).select_related("user").order_by("user__username")
    return render(request,"events/team.html",{"event":event,"form":form,"members":members})



@login_required
def edit_contact(request,pk,rid):
    event,_=_member(request.user,pk,organizer=True)
    reg=get_object_or_404(Registration,conference=event,pk=rid)
    with transaction.atomic():
        record=get_object_or_404(Contact.objects.select_for_update(),pk=reg.contact_id)
        event_ids=Membership.objects.filter(user=request.user,role=Membership.Role.ORGANIZER).values("conference")
        if Registration.objects.filter(contact=record).exclude(conference__in=event_ids).exists():
            messages.error(request,"Спільний контакт можна редагувати лише з правами організатора в усіх його подіях.")
            return redirect("contact",pk,rid)
        form=ContactEditForm(request.POST if request.method=="POST" else None,instance=record)
        if request.method=="POST" and form.is_valid():
            form.save()
            messages.success(request,"Контакт оновлено.")
            return redirect("contact",pk,rid)
    return render(request,"events/form.html",{"form":form,"heading":"Редагувати контакт","sub":"Email не змінюється, бо за ним визначаються унікальні контакти.","event":event})
