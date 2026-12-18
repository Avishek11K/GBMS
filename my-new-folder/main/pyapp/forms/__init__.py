"""Forms grouped by feature. `from pyapp.forms import X` keeps working."""
from pyapp.forms.base import StyledForm, Form, ModelForm, clean_phone_field  # noqa: F401
from pyapp.forms.accounts import RegisterForm, LoginForm, ProfileForm  # noqa: F401
from pyapp.forms.rooms import RoomForm, validate_new_images, RoomFilterForm  # noqa: F401
from pyapp.forms.rentals import ApplicationForm, JoinRoomForm, TenancyForm, AddTenancyForm, ChargeForm  # noqa: F401
from pyapp.forms.billing import MeterForm, ItemForm, PaymentForm, ClaimForm, MonthForm  # noqa: F401
from pyapp.forms.complaints import ComplaintForm, ReplyForm, StatusForm  # noqa: F401
from pyapp.forms.payments import PaymentSettingsForm  # noqa: F401
