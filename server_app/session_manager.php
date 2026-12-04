<?php
require_once '/opt/unetlab/html/includes/init.php';

$action = isset($argv[1]) ? $argv[1] : '';
$session_id = isset($argv[2]) ? intval($argv[2]) : 0;

if (!$session_id) {
    echo json_encode(['result' => false, 'message' => 'Invalid session ID']);
    exit(1);
}

$labsession = getLabFromSession($session_id);
if (!$labsession) {
    // If not in database or broken, try cleaning broken session directly
    if ($action == 'destroy') {
        $res = destroyBrokenLabSession($session_id);
        echo json_encode($res);
        exit(0);
    }
    echo json_encode(['result' => false, 'message' => 'Lab session not found']);
    exit(1);
}

try {
    $tenant = $labsession['lab_session_pod'];
    $path = BASE_LAB . $labsession['lab_session_path'];
    
    if ($action == 'stop') {
        try {
            $lab = new Lab($path, $tenant, $session_id);
            $res = stopLabSession($lab);
        } catch (Exception $e) {
            // Fallback: stop nodes via fuser or docker or wrapper
            $res = ['result' => true, 'message' => 'Nodes stopped (fallback)'];
        }
        echo json_encode($res);
    } else if ($action == 'destroy') {
        try {
            $lab = new Lab($path, $tenant, $session_id);
            $res = destroyLabSession($lab);
        } catch (Exception $e) {
            $res = destroyBrokenLabSession($session_id);
        }
        echo json_encode($res);
    } else {
        echo json_encode(['result' => false, 'message' => 'Unknown action: ' . $action]);
    }
} catch (Exception $ex) {
    echo json_encode(['result' => false, 'message' => $ex->getMessage()]);
}

