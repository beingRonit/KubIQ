
"""Sender families. All brands and domains are fictional (.example is reserved)."""

FAMILIES = {
    # Banks
    "exbank": {
        "domain": "alerts.examplebank.example",
        "brand": "Example Bank",
        "role": "bank",
    },
    "northstarbank": {
        "domain": "alerts.northstarbank.example",
        "brand": "Northstar Bank",
        "role": "bank",
    },
    "riverbank": {
        "domain": "notify.riverbank.example",
        "brand": "River Bank",
        "role": "bank",
    },

    # UPI / payment apps
    "paywave": {
        "domain": "mail.paywave.example",
        "brand": "PayWave",
        "role": "payment_app",
    },
    "quickpay": {
        "domain": "alerts.quickpay.example",
        "brand": "QuickPay",
        "role": "payment_app",
    },
    "tapmoney": {
        "domain": "mail.tapmoney.example",
        "brand": "TapMoney",
        "role": "payment_app",
    },

    # Food
    "foodie": {
        "domain": "mail.foodie.example",
        "brand": "Foodie",
        "merchant": "FOODIE",
        "category": "Food",
        "role": "merchant",
    },
    "mealbox": {
        "domain": "orders.mealbox.example",
        "brand": "MealBox",
        "merchant": "MEALBOX",
        "category": "Food",
        "role": "merchant",
    },
    "biteclub": {
        "domain": "mail.biteclub.example",
        "brand": "BiteClub",
        "merchant": "BITECLUB",
        "category": "Food",
        "role": "merchant",
    },
    "freshkart": {
        "domain": "mail.freshkart.example",
        "brand": "Freshkart",
        "merchant": "FRESHKART",
        "category": "Groceries",
        "role": "merchant",
    },
    "dailybasket": {
        "domain": "orders.dailybasket.example",
        "brand": "DailyBasket",
        "merchant": "DAILYBASKET",
        "category": "Groceries",
        "role": "merchant",
    },
    "greenmart": {
        "domain": "mail.greenmart.example",
        "brand": "GreenMart",
        "merchant": "GREENMART",
        "category": "Groceries",
        "role": "merchant",
    },
    "pantrylane": {
        "domain": "orders.pantrylane.example",
        "brand": "PantryLane",
        "merchant": "PANTRYLANE",
        "category": "Groceries",
        "role": "merchant",
    },

    # Shopping
    "shopnest": {
        "domain": "orders.shopnest.example",
        "brand": "Shopnest",
        "merchant": "SHOPNEST",
        "category": "Shopping",
        "role": "merchant",
    },
    "buyhub": {
        "domain": "orders.buyhub.example",
        "brand": "BuyHub",
        "merchant": "BUYHUB",
        "category": "Shopping",
        "role": "merchant",
    },
    "cartlane": {
        "domain": "mail.cartlane.example",
        "brand": "CartLane",
        "merchant": "CARTLANE",
        "category": "Shopping",
        "role": "merchant",
    },
    "megastore": {
        "domain": "orders.megastore.example",
        "brand": "MegaStore",
        "merchant": "MEGASTORE",
        "category": "Shopping",
        "role": "merchant",
    },
    "homeharbor": {
        "domain": "orders.homeharbor.example",
        "brand": "HomeHarbor",
        "merchant": "HOMEHARBOR",
        "category": "Shopping",
        "role": "merchant",
    },

    # Travel
    "cabgo": {
        "domain": "rides.cabgo.example",
        "brand": "CabGo",
        "merchant": "CABGO",
        "category": "Travel",
        "role": "merchant",
    },
    "rideflow": {
        "domain": "mail.rideflow.example",
        "brand": "RideFlow",
        "merchant": "RIDEFLOW",
        "category": "Travel",
        "role": "merchant",
    },
    "triptrail": {
        "domain": "bookings.triptrail.example",
        "brand": "TripTrail",
        "merchant": "TRIPTRAIL",
        "category": "Travel",
        "role": "merchant",
    },
    "skyroute": {
        "domain": "tickets.skyroute.example",
        "brand": "SkyRoute",
        "merchant": "SKYROUTE",
        "category": "Travel",
        "role": "merchant",
    },
    "railnest": {
        "domain": "tickets.railnest.example",
        "brand": "RailNest",
        "merchant": "RAILNEST",
        "category": "Travel",
        "role": "merchant",
    },

    # Utilities
    "brightpower": {
        "domain": "billing.brightpower.example",
        "brand": "Bright Power",
        "merchant": "BRIGHT POWER",
        "category": "Utilities",
        "role": "merchant",
    },
    "citywater": {
        "domain": "billing.citywater.example",
        "brand": "CityWater",
        "merchant": "CITYWATER",
        "category": "Utilities",
        "role": "merchant",
    },
    "netconnect": {
        "domain": "billing.netconnect.example",
        "brand": "NetConnect",
        "merchant": "NETCONNECT",
        "category": "Utilities",
        "role": "merchant",
    },
    "metrogrid": {
        "domain": "billing.metrogrid.example",
        "brand": "MetroGrid",
        "merchant": "METROGRID",
        "category": "Utilities",
        "role": "merchant",
    },

    # Subscriptions
    "streambox": {
        "domain": "mail.streambox.example",
        "brand": "StreamBox",
        "merchant": "STREAMBOX",
        "category": "Subscriptions",
        "role": "merchant",
    },
    "tunesphere": {
        "domain": "billing.tunesphere.example",
        "brand": "TuneSphere",
        "merchant": "TUNESPHERE",
        "category": "Subscriptions",
        "role": "merchant",
    },
    "cloudplus": {
        "domain": "payments.cloudplus.example",
        "brand": "CloudPlus",
        "merchant": "CLOUDPLUS",
        "category": "Subscriptions",
        "role": "merchant",
    },
    "readcloud": {
        "domain": "billing.readcloud.example",
        "brand": "ReadCloud",
        "merchant": "READCLOUD",
        "category": "Subscriptions",
        "role": "merchant",
    },
    "carepoint": {
        "domain": "receipts.carepoint.example",
        "brand": "CarePoint Pharmacy",
        "merchant": "CAREPOINT",
        "category": "Health",
        "role": "merchant",
    },
    "sureharbor": {
        "domain": "policy.sureharbor.example",
        "brand": "SureHarbor Insurance",
        "merchant": "SUREHARBOR",
        "category": "Other",
        "role": "merchant",
    },
    "festivemarket": {
        "domain": "orders.festivemarket.example",
        "brand": "Festive Market",
        "merchant": "FESTIVE MARKET",
        "category": "Shopping",
        "role": "merchant",
        "festival_only": True,
    },
    "weekstream": {
        "domain": "billing.weekstream.example",
        "brand": "WeekStream",
        "merchant": "WEEKSTREAM",
        "category": "Subscriptions",
        "role": "merchant",
        "recurrence_only": True,
    },
    "quartertel": {
        "domain": "billing.quartertel.example",
        "brand": "QuarterTel",
        "merchant": "QUARTERTEL",
        "category": "Utilities",
        "role": "merchant",
        "recurrence_only": True,
    },
    "telestar": {
        "domain": "billing.telestar.example",
        "brand": "Telestar Telecom",
        "merchant": "TELESTAR",
        "category": "Utilities",
        "role": "merchant",
    },
    "cardcrest": {
        "domain": "alerts.cardcrest.example",
        "brand": "CardCrest",
        "role": "card_issuer",
    },

    # Loans / EMI
    "quickloan": {
        "domain": "collections.quickloan.example",
        "brand": "QuickLoan",
        "merchant": "QUICKLOAN",
        "category": "EMI_Loan",
        "role": "merchant",
    },
    "lendwise": {
        "domain": "alerts.lendwise.example",
        "brand": "LendWise",
        "merchant": "LENDWISE",
        "category": "EMI_Loan",
        "role": "merchant",
    },

    # Payroll
    "acmepay": {
        "domain": "payroll.acmetech.example",
        "brand": "ACME Tech Payroll",
        "role": "payroll",
    },
    "brightpay": {
        "domain": "payroll.brightworks.example",
        "brand": "BrightWorks Payroll",
        "role": "payroll",
    },
    "orbitpay": {
        "domain": "salary.orbitlabs.example",
        "brand": "Orbit Labs Payroll",
        "role": "payroll",
    },
    "novamarket": {
        "domain": "orders.novamarket.example",
        "brand": "NovaMarket",
        "merchant": "NOVAMARKET",
        "category": "Shopping",
        "role": "merchant",
        "anomaly_only": True,
    },
}
