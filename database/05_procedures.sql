-- =====================================================================
--  ReLoop - File 05: Stored function and stored procedure
-- =====================================================================

DROP FUNCTION  IF EXISTS fn_available_units;
DROP PROCEDURE IF EXISTS sp_auto_allocate;

DELIMITER $$

-- ---------------------------------------------------------------------
-- F1. fn_available_units(resource, start, end)
--     How many units of a resource are free for the whole date window?
--     A unit is free when it is usable (not damaged/retired), has no open
--     maintenance ticket, is not physically checked out, and is not reserved
--     for another event on overlapping dates.
-- ---------------------------------------------------------------------
CREATE FUNCTION fn_available_units(p_resource_id INT UNSIGNED, p_start DATE, p_end DATE)
RETURNS INT
READS SQL DATA
BEGIN
    DECLARE v_count INT DEFAULT 0;

    SELECT COUNT(*) INTO v_count
      FROM resource_units u
     WHERE u.resource_id = p_resource_id
       AND u.condition_state NOT IN ('DAMAGED','RETIRED')
       AND NOT EXISTS (SELECT 1 FROM maintenance m
                        WHERE m.unit_id = u.unit_id AND m.status IN ('OPEN','IN_PROGRESS'))
       AND NOT EXISTS (SELECT 1
                         FROM allocations a
                         JOIN requests rq ON rq.request_id = a.request_id
                         JOIN events   e  ON e.event_id    = rq.event_id
                        WHERE a.unit_id = u.unit_id
                          AND (a.status = 'CHECKED_OUT'
                               OR (a.status = 'RESERVED'
                                   AND e.start_date <= p_end
                                   AND e.end_date   >= p_start)));
    RETURN v_count;
END$$

-- ---------------------------------------------------------------------
-- P1. sp_auto_allocate(request, OUT allocated)
--     Smart allocation for an APPROVED request. For every request line it
--     reserves the still-needed number of free units, ranked by:
--       1. locality     - units owned by the event's own department first
--       2. wear-levelling - least-used units first (spreads wear evenly)
--       3. condition    - NEW, then GOOD, then FAIR
--     A single INSERT ... SELECT with the ROW_NUMBER() window function picks
--     the top-N units per resource. Only (request_id, unit_id) is stored: the
--     resource type is a property of the unit. Trigger T1 re-validates every
--     row (type requested, quantity not exceeded, no double booking).
-- ---------------------------------------------------------------------
CREATE PROCEDURE sp_auto_allocate(IN p_request_id INT UNSIGNED, OUT p_allocated INT)
BEGIN
    DECLARE v_status VARCHAR(12);
    DECLARE v_start  DATE;
    DECLARE v_end    DATE;
    DECLARE v_dept   INT UNSIGNED;
    DECLARE v_locked INT;

    SELECT rq.status, e.start_date, e.end_date, e.dept_id
      INTO v_status, v_start, v_end, v_dept
      FROM requests rq JOIN events e ON e.event_id = rq.event_id
     WHERE rq.request_id = p_request_id
       FOR UPDATE;

    IF v_status IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Request not found';
    END IF;
    IF v_status <> 'APPROVED' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only APPROVED requests can be auto-allocated';
    END IF;

    -- Row-lock the candidate units so two concurrent allocations queue up.
    SELECT COUNT(*) INTO v_locked
      FROM resource_units u
      JOIN request_items ri ON ri.resource_id = u.resource_id
     WHERE ri.request_id = p_request_id
       FOR UPDATE;

    INSERT INTO allocations (request_id, unit_id, status)
    SELECT ranked.request_id, ranked.unit_id, 'RESERVED'
      FROM (
            SELECT ri.request_id,
                   ri.resource_id,
                   u.unit_id,
                   CAST(ri.qty_requested AS SIGNED)
                     - (SELECT COUNT(*)
                          FROM allocations a2
                          JOIN resource_units u2 ON u2.unit_id = a2.unit_id
                         WHERE a2.request_id  = ri.request_id
                           AND u2.resource_id = ri.resource_id
                           AND a2.status IN ('RESERVED','CHECKED_OUT','RETURNED')) AS still_needed,
                   ROW_NUMBER() OVER (
                       PARTITION BY ri.resource_id
                       ORDER BY (u.owner_dept_id = v_dept) DESC,
                                (SELECT COUNT(*) FROM allocations a3
                                  WHERE a3.unit_id = u.unit_id AND a3.status = 'RETURNED') ASC,
                                FIELD(u.condition_state, 'NEW', 'GOOD', 'FAIR'),
                                u.unit_id
                   ) AS pick_order
              FROM request_items ri
              JOIN resource_units u ON u.resource_id = ri.resource_id
             WHERE ri.request_id = p_request_id
               AND u.condition_state NOT IN ('DAMAGED','RETIRED')
               AND NOT EXISTS (SELECT 1 FROM maintenance m
                                WHERE m.unit_id = u.unit_id AND m.status IN ('OPEN','IN_PROGRESS'))
               AND NOT EXISTS (SELECT 1
                                 FROM allocations a
                                 JOIN requests rq ON rq.request_id = a.request_id
                                 JOIN events   e  ON e.event_id    = rq.event_id
                                WHERE a.unit_id = u.unit_id
                                  AND (a.status = 'CHECKED_OUT'
                                       OR (a.status = 'RESERVED'
                                           AND e.start_date <= v_end
                                           AND e.end_date   >= v_start)))
               AND NOT EXISTS (SELECT 1 FROM allocations a4
                                WHERE a4.request_id = ri.request_id AND a4.unit_id = u.unit_id)
           ) AS ranked
     WHERE ranked.pick_order <= ranked.still_needed;

    SET p_allocated = ROW_COUNT();

    INSERT INTO activity_log (entity_type, entity_id, action, details)
    VALUES ('request', p_request_id, 'AUTO_ALLOCATED',
            CONCAT('sp_auto_allocate reserved ', p_allocated, ' unit(s) for request #', p_request_id));
END$$

DELIMITER ;
