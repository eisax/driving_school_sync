┌─────────────────┐                    ┌─────────────────┐
│    ERPNext      │                    │     Odoo        │
│  Driving School │◄──────────────────►│  Test Module    │
│                 │   Sync Service      │                 │
│ - Students      │   (Python Daemon)   │ - test.student  │
│ - Exams         │                    │ - test.survey   │
│ - Questions     │                    │ - test.question │
│ - Exam Attempts │                    │ - test.user_input│
└─────────────────┘                    └─────────────────┘