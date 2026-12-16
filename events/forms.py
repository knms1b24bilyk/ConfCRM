from django import forms
from django.contrib.auth import get_user_model
from .models import Conference, Contact, Interaction, Membership, Registration, Room, Talk

class DT(forms.DateTimeInput):
    input_type="datetime-local"
    def __init__(self):
        super().__init__(format="%Y-%m-%dT%H:%M")

class ConferenceForm(forms.ModelForm):
    class Meta:
        model=Conference
        fields=["title","venue","start_at","end_at","deadline","is_open"]
        widgets={"start_at":DT(),"end_at":DT(),"deadline":DT()}

    def clean(self):
        data=super().clean()
        if data.get("is_open") and data.get("deadline"):
            from django.utils import timezone
            if data["deadline"] < timezone.now():
                self.add_error("deadline","Для відкритої реєстрації дедлайн не може бути в минулому.")
        return data

class MembershipForm(forms.Form):
    username=forms.CharField(label="Логін наявного працівника",max_length=150)
    role=forms.ChoiceField(label="Роль",choices=Membership.Role.choices)

    def clean_username(self):
        try:
            return get_user_model().objects.get(username=self.cleaned_data["username"],is_active=True)
        except get_user_model().DoesNotExist:
            raise forms.ValidationError("Активний обліковий запис не знайдено.")

class ApplyForm(forms.Form):
    name=forms.CharField(label="ПІБ",max_length=140)
    email=forms.EmailField(label="Email")
    organization=forms.CharField(label="Організація",max_length=140,required=False)
    kind=forms.ChoiceField(label="Тип участі",choices=Registration.Kind.choices)
    title=forms.CharField(label="Назва доповіді (для доповідача)",max_length=160,required=False)
    abstract=forms.CharField(label="Анотація (для доповідача)",max_length=1500,required=False,widget=forms.Textarea(attrs={"rows":3}))
    def clean(self):
        data=super().clean()
        if data.get("kind")==Registration.Kind.SPEAKER:
            for key in ("title","abstract"):
                if not data.get(key): self.add_error(key,"Заповніть це поле для доповідача.")
        return data

class ContactEditForm(forms.ModelForm):
    class Meta:
        model=Contact
        fields=["name","organization"]


class RoomForm(forms.ModelForm):
    class Meta:
        model=Room
        fields=["name"]

class InteractionForm(forms.ModelForm):
    class Meta:
        model=Interaction
        fields=["channel","note"]
        widgets={"note":forms.Textarea(attrs={"rows":4})}

class SlotForm(forms.Form):
    talk=forms.ModelChoiceField(label="Доповідь",queryset=Talk.objects.none())
    room=forms.ModelChoiceField(label="Зал",queryset=Room.objects.none())
    start_at=forms.DateTimeField(label="Початок",widget=DT())
    end_at=forms.DateTimeField(label="Завершення",widget=DT())
    def __init__(self,*args,conference,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["talk"].queryset=Talk.objects.filter(registration__conference=conference,status=Talk.Status.APPROVED)
        self.fields["room"].queryset=Room.objects.filter(conference=conference)
