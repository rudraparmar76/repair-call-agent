-- Tomorrow's schedule, grouped by technician and ordered by time.
SELECT t.name AS technician,
       s.label AS time_slot,
       c.name AS customer,
       f.appliance,
       f.status,
       f.reason
FROM final_schedule f
JOIN technicians t ON t.id = f.technician_id
JOIN customers c   ON c.id = f.customer_id
JOIN time_slots s  ON s.code = f.slot
WHERE f.visit_date = CURRENT_DATE + 1
ORDER BY t.id, s.start_time;
