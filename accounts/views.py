from django.contrib.auth.views import PasswordChangeView


class PasswordChange(PasswordChangeView):
    def form_valid(self, form):
        response = super().form_valid(form)
        if self.request.user.must_change_password:
            self.request.user.must_change_password = False
            self.request.user.save(update_fields=["must_change_password"])
        return response
