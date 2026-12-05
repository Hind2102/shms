"""Fictional people and current area accountability for the seeded refinery."""

from dataclasses import dataclass

from .models import Role


@dataclass(frozen=True)
class Staff:
    name: str
    role: Role
    employee_id: str
    plant: str

    @property
    def label(self) -> str:
        title = {
            Role.REPORTER: "Employee",
            Role.AREA_OWNER: "Area Owner",
            Role.SUPERVISOR: "Safety Supervisor",
            Role.MANAGER: "Director",
        }[self.role]
        return f"{self.name} · {title} · {self.employee_id} · {self.plant}"


# Retain the original nine sign-ins and their insertion order for existing clients.
STAFF = {
    "ahmed": Staff("Ahmad", Role.REPORTER, "EMP-1001", "Hydrate & Precipitation"),
    "fatima": Staff("Fatima", Role.REPORTER, "EMP-1002", "Clarification"),
    "ravi": Staff("Ravi", Role.REPORTER, "EMP-1003", "Digestion"),
    "khalid": Staff("Khalid", Role.AREA_OWNER, "EMP-2001", "Digestion"),
    "mariam": Staff("Mariam", Role.AREA_OWNER, "EMP-2002", "Clarification"),
    "omar": Staff("Omar", Role.AREA_OWNER, "EMP-2003", "Hydrate & Precipitation"),
    "noura": Staff("Noura", Role.AREA_OWNER, "EMP-2004", "Workshops & Stores"),
    "sara": Staff("Sara", Role.SUPERVISOR, "EMP-3001", "Site-wide"),
    "yousef": Staff("Yusuf", Role.MANAGER, "EMP-4001", "Site-wide"),
    "tariq": Staff("Tariq", Role.AREA_OWNER, "EMP-2005", "Calcination"),
    "layla": Staff("Layla", Role.AREA_OWNER, "EMP-2006", "Laboratory"),
    "nadia": Staff("Nadia", Role.REPORTER, "EMP-1004", "Calcination"),
    "bilal": Staff("Bilal", Role.REPORTER, "EMP-1005", "Workshops & Stores"),
    "hessa": Staff("Hessa", Role.REPORTER, "EMP-1006", "Laboratory"),
}

# Area insertion order is also stable: the first nine IDs predate the map extensions.
ZONE_OWNER = {
    "BXH": "khalid",
    "GRD": "khalid",
    "DIG": "khalid",
    "CLR": "mariam",
    "FLT": "mariam",
    "PRC": "omar",
    "CAL": "tariq",
    "TNK": "omar",
    "PWR": "omar",
    "EVP": "omar",
    "HYD": "omar",
    "ALS": "tariq",
    "LIM": "mariam",
    "WKS": "noura",
    "WTR": "omar",
    "LAB": "layla",
}
