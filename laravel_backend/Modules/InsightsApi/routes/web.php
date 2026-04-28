<?php

use Illuminate\Support\Facades\Route;
use Modules\InsightsApi\Http\Controllers\InsightsApiController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('insightsapis', InsightsApiController::class)->names('insightsapi');
});
