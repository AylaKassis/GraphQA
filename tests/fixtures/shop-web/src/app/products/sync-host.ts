import { InjectionToken } from '@angular/core';

export interface SyncHost {
  baseUrl(): string;
}

export const SYNC_HOST = new InjectionToken<SyncHost>('SYNC_HOST');
