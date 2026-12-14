---
id: US-5
title: Send appointment reminders by SMS
value: medium
priority: could
status: draft
estimate: 8
---
As a pet owner, I want to receive an SMS reminder the day before a visit, so that I do not miss the appointment.

## Acceptance criteria
1. Given a visit is booked for tomorrow, when the daily reminder job runs at 18:00, then the owner receives an SMS with the pet's name, the date and the clinic's phone number.
2. Given the owner has no mobile number, when the job runs, then no SMS is sent and the visit is listed in the "could not remind" report.
