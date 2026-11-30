-- 智慧养老守护云 · 数据库初始化脚本
-- 说明：表结构基于实施清单第 4 节，只做两类改动（不改原字段名）：
--   1) event 增加 static_seconds / raw_payload —— 分级和基线重建必需，排障必需
--   2) ticket 增加 accepted_at / arrived_at / result / note —— "响应时效"演示必需
--   3) 补索引、统一 utf8mb4、时间默认值
--
-- ⚠ 第 0 行这句必须有：Windows 的 mysql 客户端默认按 GBK 读文件，
--   没有它，中文姓名会在 INSERT 时报 ERROR 1366 Incorrect string value。

SET NAMES utf8mb4;

CREATE DATABASE IF NOT EXISTS elder_care
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE elder_care;

-- ---------------------------------------------------------------- 1. 老人档案
CREATE TABLE IF NOT EXISTS elderly (
  id                BIGINT PRIMARY KEY,
  name              VARCHAR(50) NOT NULL,
  room              VARCHAR(50),
  emergency_contact VARCHAR(50),
  consent           TINYINT DEFAULT 0,          -- 家属授权开关：0 未授权 / 1 已授权
  created_at        DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

-- ---------------------------------------------------------------- 2. 事件
CREATE TABLE IF NOT EXISTS event (
  id             BIGINT PRIMARY KEY AUTO_INCREMENT,
  elderly_id     BIGINT       NOT NULL,
  event_type     VARCHAR(30)  NOT NULL,
  confidence     DECIMAL(4,3) DEFAULT 0,
  area           VARCHAR(30)  DEFAULT 'unknown',
  level          TINYINT      DEFAULT 0,
  static_seconds INT          DEFAULT 0,
  occurred_at    DATETIME     NOT NULL,
  raw_payload    JSON,
  created_at     DATETIME     DEFAULT CURRENT_TIMESTAMP,
  KEY idx_event_elderly_time (elderly_id, occurred_at),
  KEY idx_event_time (occurred_at)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

-- ---------------------------------------------------------------- 3. 行为基线
CREATE TABLE IF NOT EXISTS baseline (
  elderly_id        BIGINT NOT NULL,
  stat_date         DATE   NOT NULL,
  active_minutes    INT    DEFAULT 0,
  usual_area        VARCHAR(30),
  max_static_minutes INT   DEFAULT 0,
  PRIMARY KEY (elderly_id, stat_date)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

-- ---------------------------------------------------------------- 4. 工单
CREATE TABLE IF NOT EXISTS ticket (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT,
  event_id    BIGINT NOT NULL,
  grid_worker VARCHAR(50),
  status      VARCHAR(20) NOT NULL DEFAULT 'pending',   -- pending/accepted/arrived/closed
  accepted_at DATETIME NULL,
  arrived_at  DATETIME NULL,
  created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
  closed_at   DATETIME NULL,
  result      VARCHAR(20) NULL,                          -- handled / false_alarm
  note        VARCHAR(200) NULL,
  KEY idx_ticket_status (status),
  KEY idx_ticket_event (event_id),
  KEY idx_ticket_created (created_at)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

-- ---------------------------------------------------------------- 5. 误报反馈
CREATE TABLE IF NOT EXISTS feedback (
  id             BIGINT PRIMARY KEY AUTO_INCREMENT,
  event_id       BIGINT NOT NULL,
  is_false_alarm TINYINT DEFAULT 0,
  note           VARCHAR(200),
  reporter       VARCHAR(50),
  created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
  KEY idx_feedback_event (event_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

-- ---------------------------------------------------------------- 演示基础数据
INSERT INTO elderly (id, name, room, emergency_contact, consent) VALUES
  (1001, '张桂芳', '3-201', '张伟 138****1234', 1),
  (1002, '李国强', '3-305', '李娜 139****5678', 1),
  (1003, '王秀英', '5-102', '王强 137****9012', 0)
ON DUPLICATE KEY UPDATE name = VALUES(name);
