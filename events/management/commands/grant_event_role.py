from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand,CommandError
from events.models import Conference,Membership

class Command(BaseCommand):
    help="Призначення ролі на конкретну конференцію (адміністратор середовища)"
    def add_arguments(self,p):
        p.add_argument("conference",type=int)
        p.add_argument("username")
        p.add_argument("role",choices=Membership.Role.values)
    def handle(self,*args,**opts):
        User=get_user_model()
        try:
            e=Conference.objects.get(pk=opts["conference"])
            u=User.objects.get(username=opts["username"])
        except (Conference.DoesNotExist,User.DoesNotExist) as e:
            raise CommandError("Подію або користувача не знайдено.") from e
        Membership.objects.update_or_create(conference=e,user=u,defaults={"role":opts["role"]})
        self.stdout.write(self.style.SUCCESS("Роль збережено."))
