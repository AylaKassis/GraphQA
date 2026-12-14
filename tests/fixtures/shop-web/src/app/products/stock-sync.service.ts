import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { SYNC_HOST, SyncHost } from './sync-host';

// The base URL comes from whatever implements SyncHost at run time: GraphQA cannot know it.
@Injectable({ providedIn: 'root' })
export class StockSyncService {
  private readonly http = inject(HttpClient);
  private readonly host: SyncHost = inject(SYNC_HOST);

  refresh(id: number) {
    return this.http.get<number>(this.host.baseUrl() + '/products/' + id);
  }
}
