import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '../../environments/environment';

@Injectable({ providedIn: 'root' })
export class ProductService {
  private readonly http = inject(HttpClient);
  private readonly url = environment.apiUrl + 'products';
  private lastQuery = '';

  list() {
    return this.http.get<string[]>(this.url);
  }

  get(id: number) {
    return this.http.get<string>(`${this.url}/${id}`);
  }

  update(id: number, body: unknown) {
    return this.http.put<string>(`${this.url}/${id}`, body);
  }

  // known contract error: the backend accepts POST for this path
  uploadImage(id: number, file: unknown) {
    return this.http.put<string>(`${this.url}/${id}/image`, file);
  }

  // known contract error: the backend has no such endpoint
  reviews(id: number) {
    return this.http.get<string[]>(this.url + '/' + id + '/reviews');
  }

  buy(id: number) {
    return this.http.post<string>(environment.apiUrl + 'checkout', { productId: id });
  }

  search(q: string) {
    this.lastQuery = q;
    return this.http.get<string[]>(`${this.url}?q=${this.lastQuery}`);
  }
}
