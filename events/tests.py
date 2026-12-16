from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError,transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .models import Conference,Contact,Registration,Membership,Talk,Room,CheckIn,Slot
from .services import schedule

class CRMFixtures:
    @classmethod
    def setUpTestData(cls):
        U=get_user_model()
        cls.org=U.objects.create_user(username="org")
        cls.desk=U.objects.create_user(username="desk")
        cls.other=U.objects.create_user(username="other")
        cls.start=(timezone.now()+timedelta(days=3)).replace(second=0,microsecond=0)
        cls.event=Conference.objects.create(title="Demo Conf",venue="Test",start_at=cls.start,
                  end_at=cls.start+timedelta(hours=5),deadline=cls.start+timedelta(hours=2),is_open=True)
        cls.closed=Conference.objects.create(title="Closed",venue="Test",start_at=cls.start,
                  end_at=cls.start+timedelta(hours=5),deadline=cls.start,is_open=False)
        Membership.objects.create(conference=cls.event,user=cls.org,role="organizer")
        Membership.objects.create(conference=cls.event,user=cls.desk,role="desk")
        Membership.objects.create(conference=cls.closed,user=cls.other,role="organizer")
        cls.a=Contact.objects.create(email="speaker@example.test",name="Speaker")
        cls.b=Contact.objects.create(email="guest@example.test",name="Guest")
        cls.reg=Registration.objects.create(conference=cls.event,contact=cls.a,status="confirmed",kind="speaker")
        cls.guest=Registration.objects.create(conference=cls.event,contact=cls.b,status="pending",kind="guest")
        cls.one=Talk.objects.create(registration=cls.reg,title="First",abstract="A",status="approved")
        cls.two=Talk.objects.create(registration=cls.guest,title="Second",abstract="B",status="approved")
        cls.same=Talk.objects.create(registration=cls.reg,title="Same speaker",abstract="C",status="approved")
        cls.room=Room.objects.create(conference=cls.event,name="A")
        cls.room_b=Room.objects.create(conference=cls.event,name="B")
        cls.external=Room.objects.create(conference=cls.closed,name="Other event")
    def url(self,n,*p): return reverse(n,args=[self.event.pk,*p])
    def slot(self,talk=None,room=None,x=0,y=30):
        return schedule(self.event,talk or self.one,room or self.room,self.start+timedelta(minutes=x),self.start+timedelta(minutes=y))

class CRMSmoke(CRMFixtures,TestCase):
    def test_public_registration_email_normalization_and_duplicate(self):
        url=self.url("apply")
        payload={"name":"New guest","email":"NEW@example.test","kind":"guest"}
        self.assertEqual(self.client.post(url,payload).status_code,302)
        payload["email"]="new@example.test"
        self.assertEqual(self.client.post(url,payload).status_code,302)
        self.assertEqual(Registration.objects.filter(contact__email="new@example.test",conference=self.event).count(),1)
    def test_speaker_application_requires_title_and_abstract(self):
        data={"name":"New speaker","email":"s@example.test","kind":"speaker"}
        response=self.client.post(self.url("apply"),data)
        self.assertContains(response,"Заповніть це поле для доповідача.")
        self.assertFalse(Contact.objects.filter(email=data["email"]).exists())
        data.update(title="New title",abstract="Text")
        self.assertEqual(self.client.post(self.url("apply"),data).status_code,302)
        self.assertTrue(Talk.objects.filter(title=data["title"],status="pending").exists())
    def test_registration_closed_after_deadline(self):
        Conference.objects.filter(pk=self.event.pk).update(deadline=timezone.now()-timedelta(minutes=1))
        self.assertEqual(self.client.get(self.url("apply")).status_code,404)
    def test_duplicate_registration_database_constraint(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Registration.objects.create(conference=self.event,contact=self.a,kind="guest")
    def test_adjacent_intervals_allowed(self):
        self.slot();self.slot(self.two,x=30,y=60)
        self.assertEqual(Slot.objects.count(),2)
    def test_room_overlap_rejected(self):
        self.slot()
        with self.assertRaisesMessage(ValidationError,"Перетин у залі"):self.slot(self.two,x=29,y=60)
    def test_speaker_overlap_in_different_rooms_rejected(self):
        self.slot()
        with self.assertRaisesMessage(ValidationError,"Перетин у розкладі доповідача"):self.slot(self.same,self.room_b,20,40)
    def test_other_speaker_other_room_allowed(self):
        self.slot();self.slot(self.two,self.room_b,10,30)
        self.assertEqual(Slot.objects.count(),2)
    def test_wrong_room_and_time_rejected(self):
        with self.assertRaises(ValidationError):self.slot(room=self.external)
        with self.assertRaises(ValidationError):self.slot(x=-1)
        with self.assertRaises(ValidationError):self.slot(x=30,y=30)
    def test_unapproved_talk_cannot_be_scheduled(self):
        self.one.status="pending";self.one.save()
        with self.assertRaises(ValidationError):self.slot()
    def test_browser_workspace_and_event_scope(self):
        self.assertEqual(self.client.get(self.url("workspace")).status_code,302)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url("workspace")).status_code,403)
        self.client.force_login(self.org)
        self.assertContains(self.client.get(self.url("workspace")),"Запланувати виступ")
        self.assertEqual(self.client.get(reverse("workspace",args=[self.closed.pk])).status_code,403)
    def test_desk_has_no_notes_no_review_no_export(self):
        self.client.force_login(self.org)
        self.client.post(self.url("contact",self.reg.pk),{"action":"note","channel":"Email","note":"Внутрішня примітка"})
        self.client.force_login(self.desk)
        self.assertNotContains(self.client.get(self.url("contact",self.reg.pk)),"Внутрішня примітка")
        self.assertEqual(self.client.post(self.url("review",self.one.pk),{"status":"declined"}).status_code,403)
        self.assertEqual(self.client.get(self.url("export")).status_code,403)
        self.assertEqual(self.client.post(self.url("contact",self.reg.pk),{"action":"status","status":"declined"}).status_code,403)
    def test_checkin_requires_confirmation_and_is_idempotent(self):
        self.client.force_login(self.desk)
        self.client.post(self.url("contact",self.guest.pk),{"action":"checkin"})
        self.assertEqual(CheckIn.objects.count(),0)
        for _ in range(2):self.client.post(self.url("contact",self.reg.pk),{"action":"checkin"})
        self.assertEqual(CheckIn.objects.count(),1)
        self.client.force_login(self.org)
        self.client.post(self.url("contact",self.reg.pk),{"action":"status","status":"declined"})
        self.reg.refresh_from_db();self.assertEqual(self.reg.status,"confirmed")
        self.assertContains(self.client.get(self.url("export")),"2;1;1;100.0")
    def test_public_schedule_published_and_rejected_talk_removed(self):
        self.slot()
        self.assertNotContains(self.client.get(self.url("public")),"First")
        self.client.force_login(self.org)
        self.client.post(self.url("state"),{"field":"published"})
        self.client.logout()
        self.assertContains(self.client.get(self.url("public")),"First")
        self.assertNotContains(self.client.get(self.url("public")),self.a.email)
        self.client.force_login(self.org)
        self.client.post(self.url("review",self.one.pk),{"status":"declined"})
        self.assertFalse(Slot.objects.filter(talk=self.one).exists())
    def test_schedule_form_and_csv_permission(self):
        self.client.force_login(self.org)
        self.assertContains(self.client.get(self.url("plan")),"Доступні лише схвалені")
        self.assertEqual(self.client.get(self.url("export")).headers["Content-Type"],"text/csv; charset=utf-8")
    def test_csrf_required_on_public_registration(self):
        from django.test import Client
        self.assertEqual(Client(enforce_csrf_checks=True).post(self.url("apply"),{"name":"Demo"}).status_code,403)

class FinalRegression(CRMFixtures,TestCase):
    def test_edit_keeps_slots_in_bounds(self):
        self.slot()
        self.client.force_login(self.org)
        from django.utils.timezone import localtime
        stamp=lambda t:localtime(t).strftime("%Y-%m-%dT%H:%M")
        data={"title":"New title","venue":"New venue","start_at":stamp(self.start+timedelta(minutes=15)),
              "end_at":stamp(self.event.end_at),"deadline":stamp(self.event.deadline),"is_open":"on"}
        r=self.client.post(self.url("edit"),data)
        self.assertContains(r,"поза межами конференції")
        self.event.refresh_from_db()
        self.assertEqual(self.event.title,"Demo Conf")
        data["start_at"]=stamp(self.start)
        self.assertRedirects(self.client.post(self.url("edit"),data),self.url("workspace"))
        self.event.refresh_from_db()
        self.assertEqual(self.event.title,"New title")

    def test_expired_event_cannot_be_opened_on_create(self):
        self.client.force_login(self.org)
        from django.utils.timezone import localtime
        stamp=lambda t:localtime(t).strftime("%Y-%m-%dT%H:%M")
        data={"title":"Bad deadline","venue":"Demo","start_at":stamp(self.start),"end_at":stamp(self.event.end_at),
              "deadline":stamp(timezone.now()-timedelta(hours=1)),"is_open":"on"}
        self.assertContains(self.client.post(reverse("new"),data),"дедлайн не може бути в минулому")
        self.assertFalse(Conference.objects.filter(title="Bad deadline").exists())

    def test_remove_last_slot_unpublishes_and_bad_id_is_404(self):
        slot=self.slot()
        self.client.force_login(self.org)
        self.client.post(self.url("state"),{"field":"published","value":"1"})
        self.assertEqual(self.client.get(self.url("plan")+"?talk=bad").status_code,404)
        self.assertContains(self.client.get(self.url("plan")+f"?talk={self.one.pk}"),"First")
        self.assertEqual(self.client.get(self.url("unschedule",slot.pk)).status_code,405)
        self.assertRedirects(self.client.post(self.url("unschedule",slot.pk)),self.url("workspace"))
        self.event.refresh_from_db()
        self.assertFalse(self.event.published)
        self.assertFalse(Slot.objects.exists())

    def test_review_reason_remains_private_and_unpublishes_only_slot(self):
        self.slot()
        self.client.force_login(self.org)
        self.client.post(self.url("state"),{"field":"published","value":"1"})
        self.client.post(self.url("review",self.one.pk),{"status":"revision","decision_note":"Internal decision detail"})
        self.one.refresh_from_db();self.event.refresh_from_db()
        self.assertEqual(self.one.decision_note,"Internal decision detail")
        self.assertFalse(self.event.published)
        self.assertNotContains(self.client.get(self.url("public")),"Internal decision detail")
        self.client.force_login(self.desk)
        self.assertNotContains(self.client.get(self.url("workspace")),"Internal decision detail")

    def test_state_is_idempotent(self):
        self.client.force_login(self.org)
        for _ in range(2):
            self.client.post(self.url("state"),{"field":"is_open","value":"0"})
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_open)
        self.assertEqual(self.client.get(self.url("public")).status_code,404)

    def test_team_permissions_scope_and_self_protection(self):
        self.client.force_login(self.desk)
        self.assertEqual(self.client.get(self.url("team")).status_code,403)
        self.assertEqual(self.client.get(self.url("edit")).status_code,403)
        self.client.force_login(self.org)
        self.assertRedirects(self.client.post(self.url("team"),{"username":"other","role":"desk"}),self.url("team"))
        member=Membership.objects.get(conference=self.event,user=self.other)
        self.assertEqual(member.role,"desk")
        mine=Membership.objects.get(conference=self.event,user=self.org)
        self.assertContains(self.client.post(self.url("team"),{"username":"org","role":"desk"}),"Не можна змінити")
        self.client.post(self.url("team"),{"action":"remove","member":mine.pk})
        self.assertTrue(Membership.objects.filter(pk=mine.pk,role="organizer").exists())
        self.assertEqual(self.client.post(self.url("team"),{"action":"remove","member":"bad"}).status_code,404)
        other_event_member=Membership.objects.get(conference=self.closed,user=self.other)
        self.assertEqual(self.client.post(self.url("team"),{"action":"remove","member":other_event_member.pk}).status_code,404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url("workspace")).status_code,200)
        self.client.force_login(self.org)
        self.assertRedirects(self.client.post(self.url("team"),{"action":"remove","member":member.pk}),self.url("team"))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url("workspace")).status_code,403)

    def test_history_visibility_by_conference_and_role(self):
        from .models import Interaction
        old=Registration.objects.create(conference=self.closed,contact=self.a,kind="guest")
        Interaction.objects.create(registration=old,channel="Email",note="Only for organizers of both")
        self.client.force_login(self.org)
        uri=self.url("contact",self.reg.pk)
        self.assertNotContains(self.client.get(uri),"Only for organizers of both")
        access=Membership.objects.create(conference=self.closed,user=self.org,role="desk")
        self.assertNotContains(self.client.get(uri),"Only for organizers of both")
        access.role="organizer";access.save()
        self.assertContains(self.client.get(uri),"Only for organizers of both")
        self.client.force_login(self.desk)
        self.assertNotContains(self.client.get(uri),"Only for organizers of both")

    def test_unicode_search_filters_and_pagination(self):
        self.a.name="Ївга Коваль";self.a.save(update_fields=["name"])
        self.client.force_login(self.org)
        url=self.url("workspace")
        self.assertContains(self.client.get(url,{"q":"ЇВГА","status":"confirmed"}),"Ївга Коваль")
        self.assertContains(self.client.get(url,{"q":"ївга","status":"declined"}),"Заявок не знайдено.")
        for i in range(26):
            person=Contact.objects.create(email=f"person{i}@example.test",name=f"Person {i:02d}")
            Registration.objects.create(conference=self.event,contact=person,kind="guest")
        self.assertContains(self.client.get(url,{"q":"Person"}),"Наступна")
        self.assertContains(self.client.get(url,{"q":"Person","page":2}),"Person 25")

    def test_demo_refuses_existing_database_without_touching_staff(self):
        from django.core.management import call_command,CommandError
        from unittest.mock import patch
        with patch.dict("os.environ",{"CRM_DEMO_PASSWORD":"unpersisted-test-only"}):
            with self.settings(DEBUG=True):
                with self.assertRaisesMessage(CommandError,"лише в чисту базу"):
                    call_command("demo")
        self.assertFalse(get_user_model().objects.filter(username="organizer").exists())



    def test_shared_contact_edit_requires_organizer_in_all_events(self):
        old=Registration.objects.create(conference=self.closed,contact=self.a,kind="guest")
        uri=self.url("edit_contact",self.reg.pk)
        data={"name":"Ївга Демо","organization":"Updated","email":"ignored@example.test"}
        self.client.force_login(self.desk)
        self.assertEqual(self.client.post(uri,data).status_code,403)
        self.client.force_login(self.org)
        self.assertRedirects(self.client.post(uri,data),self.url("contact",self.reg.pk))
        self.a.refresh_from_db()
        self.assertEqual(self.a.name,"Speaker")
        Membership.objects.create(conference=self.closed,user=self.org,role="organizer")
        self.assertRedirects(self.client.post(uri,data),self.url("contact",self.reg.pk))
        self.a.refresh_from_db()
        self.assertEqual((self.a.name,self.a.search_name,self.a.email),("Ївга Демо","ївга демо","speaker@example.test"))
