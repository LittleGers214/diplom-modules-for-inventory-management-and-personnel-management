const ru = {
  workspace: { assets: 'Имущество', processes: 'Внутренние процессы', suffix: 'рабочий контур' },
  common: { overview: 'Обзор', secure: 'защищённое соединение', logout: 'Выйти', closeMenu: 'Закрыть меню' },
  nav: {
    assets: 'Реестр имущества', departments: 'Подразделения', locations: 'Места хранения', employees: 'Сотрудники',
    categories: 'Категории', admissions: 'Типы допусков', rules: 'Правила допусков', users: 'Пользователи', audit: 'Аудит',
    commonOverview: 'Общий обзор', calendar: 'Календарь', events: 'Мероприятия', myEvents: 'Мои записи', results: 'Результаты',
    admissionRecords: 'Допуски', documents: 'Документы', inventories: 'Инвентаризации', analytics: 'Аналитика', transfers: 'Передачи',
  },
  scope: { organization: 'Вся организация', departments: 'Назначенные отделы', own: 'Собственные данные' },
  assets: {
    eyebrow: 'Учёт имущества', title: 'Реестр имущества', description: 'Регистрация, маркировка и быстрый поиск материальных объектов.',
    add: '+ Добавить объект', print: 'Распечатать метки', scan: 'Сканировать или ввести код', scanHint: 'Введите код метки и нажмите Enter',
    search: 'Название, инвентарный, серийный номер или код', emptyTitle: 'Объектов пока нет', emptyText: 'Зарегистрируйте первый объект имущества.',
  },
  inventory: { eyebrow: 'Контроль имущества', title: 'Инвентаризации', description: 'Полный цикл проверки: снимок, сканирование, расхождения, решения и итоговые документы.', create: '+ Новая инвентаризация' },
  analytics: { eyebrow: 'Аналитика', title: 'Панель контроля', description: 'Состояние имущества и ход инвентаризаций по данным системы.' },
} as const

export type MessageKey = string

export function t(key: MessageKey): string {
  return key.split('.').reduce<unknown>((value, part) => value && typeof value === 'object' ? (value as Record<string, unknown>)[part] : undefined, ru) as string ?? key
}
