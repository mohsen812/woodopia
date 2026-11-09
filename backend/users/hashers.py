from django.contrib.auth.hashers import PBKDF2PasswordHasher


class PBKDF2PasswordHasher100000(PBKDF2PasswordHasher):
    """Temporary FEEMAAS password hasher for performance testing."""
    iterations = 100000
